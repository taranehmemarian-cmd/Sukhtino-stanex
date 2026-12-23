"""بانک تجهیزات و اتصال خرابی به تجهیز (مهاجرت افزایشی، بدون حذف داده)."""
import json
from datetime import date, datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

CATALOG = Path(__file__).resolve().parent.parent / "data" / "equipment_catalog.json"
ASSET_COLUMNS = ("type_id INTEGER REFERENCES equipment_types(id)", "brand TEXT", "model TEXT",
                 "serial_number TEXT", "location TEXT", "purchase_date TEXT", "install_date TEXT", "warranty_end TEXT", "tech_specs TEXT")


def migrate(con):
    con.execute("CREATE TABLE IF NOT EXISTS equipment_categories(id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL, name TEXT NOT NULL)")
    con.execute("""CREATE TABLE IF NOT EXISTS equipment_types(id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL,
        category_id INTEGER NOT NULL REFERENCES equipment_categories(id), name TEXT NOT NULL, specs TEXT, is_active INTEGER NOT NULL DEFAULT 1)""")
    for table, columns in (("station_assets", ASSET_COLUMNS), ("fault_reports", ("asset_id INTEGER REFERENCES station_assets(id)",))):
        existing = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        for column in columns:
            if column.split()[0] not in existing:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {column}")
    for table in ("maintenance_plans", "maintenance_records"):
        if "asset_id" not in {r[1] for r in con.execute(f"PRAGMA table_info({table})")}:
            con.execute(f"ALTER TABLE {table} ADD COLUMN asset_id INTEGER REFERENCES station_assets(id)")
    con.execute("""CREATE TRIGGER IF NOT EXISTS trg_record_asset AFTER INSERT ON maintenance_records BEGIN
        UPDATE maintenance_records SET asset_id=(SELECT asset_id FROM maintenance_plans WHERE id=NEW.plan_id) WHERE id=NEW.id; END""")
    con.execute("""CREATE TABLE IF NOT EXISTS asset_parts(id INTEGER PRIMARY KEY, asset_id INTEGER NOT NULL REFERENCES station_assets(id),
        name TEXT NOT NULL, quantity INTEGER NOT NULL CHECK(quantity>0), service_company_id INTEGER,
        created_by INTEGER, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    con.execute("""CREATE TABLE IF NOT EXISTS repair_reports(id INTEGER PRIMARY KEY, asset_id INTEGER NOT NULL REFERENCES station_assets(id),
        fault_id INTEGER NOT NULL REFERENCES fault_reports(id), technician_id INTEGER, service_company_id INTEGER,
        operations TEXT NOT NULL, test_result TEXT NOT NULL, final_status TEXT, next_service_note TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    if "is_active" not in {r[1] for r in con.execute("PRAGMA table_info(equipment_categories)")}:
        con.execute("ALTER TABLE equipment_categories ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1")
    con.execute("""CREATE TABLE IF NOT EXISTS asset_images(id INTEGER PRIMARY KEY, asset_id INTEGER NOT NULL REFERENCES station_assets(id),
        kind TEXT NOT NULL, data TEXT NOT NULL, service_company_id INTEGER, created_by INTEGER, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    con.execute("""CREATE TABLE IF NOT EXISTS equipment_history(id INTEGER PRIMARY KEY, asset_id INTEGER NOT NULL REFERENCES station_assets(id),
        event TEXT NOT NULL, service_company_id INTEGER, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    fields = ["name", "code", "status"] + [c.split()[0] for c in ASSET_COLUMNS]
    changed = " OR ".join(f"OLD.{f} IS NOT NEW.{f}" for f in fields)
    before = ",".join(f"'{f}',OLD.{f}" for f in fields)
    con.execute(f"""CREATE TRIGGER IF NOT EXISTS trg_asset_change AFTER UPDATE ON station_assets WHEN {changed} BEGIN
        INSERT INTO equipment_history(asset_id,event) VALUES(NEW.id,'مقادیر پیشین: ' || json_object({before})); END""")
    con.execute("""CREATE TRIGGER IF NOT EXISTS trg_fault_state AFTER UPDATE OF workflow_status ON fault_reports
        WHEN NEW.asset_id IS NOT NULL AND OLD.workflow_status IS NOT NEW.workflow_status BEGIN
        INSERT INTO equipment_history(asset_id,event,service_company_id) VALUES(NEW.asset_id,
        'خرابی ' || NEW.id || ': ' || IFNULL(OLD.workflow_status,'-') || ' ← ' || IFNULL(NEW.workflow_status,'-'), NEW.service_company_id); END""")
    con.execute("CREATE INDEX IF NOT EXISTS ix_fault_asset ON fault_reports(asset_id)")
    data = json.loads(CATALOG.read_text(encoding="utf-8"))
    con.executemany("INSERT OR IGNORE INTO equipment_categories(code,name) VALUES(?,?)", data["categories"])
    for code, category, name, specs in data["types"]:
        con.execute("""INSERT OR IGNORE INTO equipment_types(code,category_id,name,specs)
            SELECT ?,id,?,? FROM equipment_categories WHERE code=?""", (code, name, specs, category))
    con.commit()


def plan_status(is_active, next_date, today):
    if not is_active:
        return "غیرفعال"
    try:
        days = (date.fromisoformat(next_date[:10]) - today).days
    except (TypeError, ValueError):
        return "برنامه‌ریزی‌شده"
    if days < 0:
        return "عقب‌افتاده"
    return "سررسید امروز" if days == 0 else "نزدیک به موعد" if days <= 7 else "برنامه‌ریزی‌شده"


def asset_faults(con, asset_id):
    return con.execute("""SELECT id, description, priority, workflow_status, created_at, service_company_id
        FROM fault_reports WHERE asset_id=? ORDER BY id DESC""", (asset_id,)).fetchall()


def visible_assets(con, user):
    """دامنه دید هر نقش؛ کنترل دسترسی فقط سمت سرور."""
    base, role = "SELECT * FROM station_assets a", user.get("role")
    if user.get("is_platform_admin"):
        return con.execute(base).fetchall()
    if role in ("station_manager", "station_operator"):
        where, value = "a.station_id IN (SELECT station_id FROM user_stations WHERE user_id=?)", user.get("id")
    elif role == "service_manager":
        where, value = """a.station_id IN (SELECT c.station_id FROM station_service_contracts c
            JOIN service_companies s ON s.id=c.service_company_id AND s.is_active=1
            WHERE c.status='ACTIVE' AND c.service_company_id=?)""", user.get("service_company_id")
    elif role == "technician":
        where, value = """a.id IN (SELECT r.asset_id FROM fault_reports r JOIN fault_assignments f ON f.fault_id=r.id
            WHERE f.technician_id=? AND f.ended_at IS NULL AND r.status!='COMPLETED')""", user.get("technician_id")
    else:
        return []
    return con.execute(f"{base} WHERE {where}", (value,)).fetchall()


def health(asset_status, fault_statuses):
    """وضعیت تجهیز از گردش کار؛ خرابی تأییدنشده یا ردشده اثری ندارد."""
    if asset_status == "NEEDS_REPAIR":
        fault_statuses = [*fault_statuses, "PUBLISHED"]
    elif asset_status != "ACTIVE":
        return "خارج از سرویس" if asset_status == "OUT_OF_SERVICE" else "غیرفعال"
    active = set(fault_statuses) - {None, "PENDING", "PENDING_APPROVAL", "REJECTED", "CANCELLED", "COMPLETED"}
    if "IN_PROGRESS" in active:
        return "در حال تعمیر"
    if active - {"WAITING_CONFIRMATION"}:
        return "نیازمند تعمیر"
    return "در انتظار تأیید تعمیر" if active else "سالم"


class TypeData(BaseModel):
    code: str = Field(min_length=2, max_length=30)
    category_id: int
    name: str = Field(min_length=2, max_length=150)
    specs: str | None = None
    is_active: bool = True


class CategoryData(BaseModel):
    code: str = Field(min_length=2, max_length=30)
    name: str = Field(min_length=2, max_length=150)


class CategoryEdit(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    is_active: bool = True


class ImageData(BaseModel):
    kind: str = Field(pattern="^(asset|before|after)$")
    data: str = Field(max_length=2_000_000, pattern="^data:image/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+$")


class AssetDetails(BaseModel):
    type_id: int | None = None
    brand: str | None = None
    model: str | None = None
    serial_number: str | None = None
    location: str | None = None
    purchase_date: str | None = None
    install_date: str | None = None
    warranty_end: str | None = None
    tech_specs: str | None = Field(default=None, max_length=2000)


class PartData(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    quantity: int = Field(ge=1, le=10000)


class RepairReport(BaseModel):
    operations: str = Field(min_length=3, max_length=2000)
    test_result: str = Field(min_length=2, max_length=1000)
    final_status: str | None = Field(default=None, max_length=200)
    next_service_note: str | None = Field(default=None, max_length=500)
    parts: list[PartData] = []


class AssetLink(BaseModel):
    asset_id: int


def register(app, get_connection, get_current_user, require_platform_admin, has_station_access, require_subscription_feature, notify=None):
    con = get_connection()
    try:
        migrate(con)
    finally:
        con.close()

    def run(action):
        con = get_connection()
        try:
            # اگر فایل دیتابیس پس از اجرای سرور جایگزین شده باشد، جدول‌ها دوباره ساخته می‌شوند
            if not con.execute("SELECT 1 FROM sqlite_master WHERE name='equipment_history'").fetchone():
                migrate(con)
            result = action(con)
            con.commit()
            return result
        finally:
            con.close()

    def submit_report_for_confirmation(c, fault_id, d, user):
        """گزارش تعمیر تجهیز، مأموریتِ در حال تعمیر را به مرحله تأیید مدیر جایگاه می‌برد."""
        old = c.execute("SELECT status FROM fault_reports WHERE id=? AND workflow_status='IN_PROGRESS'", (fault_id,)).fetchone()
        if not old:
            return False
        c.execute("INSERT INTO repair_actions(fault_id,technician_id,action_description,notes) VALUES(?,?,?,?)",
                  (fault_id, user.get("technician_id"), d.operations, "نتیجه تست: " + d.test_result))
        c.execute("UPDATE fault_reports SET workflow_status='WAITING_CONFIRMATION', status='WAITING_CONFIRMATION' WHERE id=?", (fault_id,))
        c.execute("INSERT INTO fault_status_history(fault_id,old_status,new_status,changed_at) VALUES(?,?,'WAITING_CONFIRMATION',?)",
                  (fault_id, old["status"], datetime.now(ZoneInfo("Asia/Tehran")).strftime("%Y-%m-%d %H:%M:%S")))
        c.execute("""INSERT INTO fault_workflow_history(fault_id,actor_user_id,event_type,old_workflow_status,new_workflow_status,reason)
            VALUES(?,?,'SUBMITTED_FOR_CONFIRMATION','IN_PROGRESS','WAITING_CONFIRMATION',?)""",
                  (fault_id, user.get("id"), "گزارش تعمیر تجهیز ثبت شد."))
        if notify:
            notify(c, "awaiting_station_confirmation", "تعمیر در انتظار تأیید جایگاه",
                   f"تعمیرکار نتیجه مأموریت {fault_id} را ثبت کرد؛ لطفاً تأیید نهایی کنید.", "fault", fault_id,
                   event_key=f"awaiting_station_confirmation:{fault_id}")
        return True

    def asset_for(con, asset_id, user):
        row = con.execute("SELECT * FROM station_assets WHERE id=?", (asset_id,)).fetchone()
        if not row or not has_station_access(con, row["station_id"], user):
            raise HTTPException(404, "تجهیز پیدا نشد.")
        return row

    @app.get("/equipment/catalog")
    def catalog(user: dict = Depends(get_current_user)):
        return run(lambda c: {"categories": [dict(r) for r in c.execute("SELECT * FROM equipment_categories ORDER BY code")],
                              "types": [dict(r) for r in c.execute("SELECT * FROM equipment_types ORDER BY code")]})

    @app.post("/equipment/types", status_code=201)
    def add_type(d: TypeData, user: dict = Depends(get_current_user)):
        require_platform_admin(user)
        def action(c):
            if c.execute("SELECT 1 FROM equipment_types WHERE code=?", (d.code,)).fetchone():
                raise HTTPException(409, "این کد قبلاً ثبت شده است.")
            if not c.execute("SELECT 1 FROM equipment_categories WHERE id=?", (d.category_id,)).fetchone():
                raise HTTPException(422, "دسته‌بندی نامعتبر است.")
            cur = c.execute("INSERT INTO equipment_types(code,category_id,name,specs,is_active) VALUES(?,?,?,?,?)",
                            (d.code, d.category_id, d.name, d.specs, int(d.is_active)))
            return {"id": cur.lastrowid}
        return run(action)

    @app.put("/equipment/types/{type_id}")
    def edit_type(type_id: int, d: TypeData, user: dict = Depends(get_current_user)):
        require_platform_admin(user)
        def action(c):
            if c.execute("SELECT 1 FROM equipment_types WHERE code=? AND id<>?", (d.code, type_id)).fetchone():
                raise HTTPException(409, "این کد قبلاً ثبت شده است.")
            if not c.execute("SELECT 1 FROM equipment_categories WHERE id=?", (d.category_id,)).fetchone():
                raise HTTPException(422, "دسته‌بندی نامعتبر است.")
            cur = c.execute("UPDATE equipment_types SET code=?,category_id=?,name=?,specs=?,is_active=? WHERE id=?",
                            (d.code, d.category_id, d.name, d.specs, int(d.is_active), type_id))
            if not cur.rowcount:
                raise HTTPException(404, "نوع تجهیز پیدا نشد.")
            return {"message": "ذخیره شد."}
        return run(action)

    @app.post("/equipment/categories", status_code=201)
    def add_category(d: CategoryData, user: dict = Depends(get_current_user)):
        require_platform_admin(user)
        def action(c):
            if c.execute("SELECT 1 FROM equipment_categories WHERE code=?", (d.code,)).fetchone():
                raise HTTPException(409, "این کد قبلاً ثبت شده است.")
            c.execute("INSERT INTO equipment_categories(code,name) VALUES(?,?)", (d.code, d.name))
            return {"message": "دسته ثبت شد."}
        return run(action)

    @app.put("/equipment/categories/{category_id}")
    def edit_category(category_id: int, d: CategoryEdit, user: dict = Depends(get_current_user)):
        require_platform_admin(user)
        def action(c):
            if not c.execute("UPDATE equipment_categories SET name=?, is_active=? WHERE id=?", (d.name, int(d.is_active), category_id)).rowcount:
                raise HTTPException(404, "دسته پیدا نشد.")
            return {"message": "ذخیره شد."}
        return run(action)

    def seen(c, asset_id, user):
        if asset_id not in [r["id"] for r in visible_assets(c, user)]:
            raise HTTPException(404, "تجهیز پیدا نشد.")

    @app.post("/equipment/assets/{asset_id}/images", status_code=201)
    def add_image(asset_id: int, d: ImageData, user: dict = Depends(get_current_user)):
        if user.get("role") not in ("station_manager", "technician"):
            raise HTTPException(403, "دسترسی مجاز نیست.")
        def action(c):
            seen(c, asset_id, user)
            c.execute("INSERT INTO asset_images(asset_id,kind,data,service_company_id,created_by) VALUES(?,?,?,?,?)",
                      (asset_id, d.kind, d.data, user.get("service_company_id"), user.get("id")))
            return {"message": "تصویر ثبت شد."}
        return run(action)

    @app.get("/equipment/assets/{asset_id}/images")
    def images(asset_id: int, user: dict = Depends(get_current_user)):
        def action(c):
            seen(c, asset_id, user)
            rows = c.execute("SELECT kind, data, created_at, service_company_id FROM asset_images WHERE asset_id=? ORDER BY id DESC LIMIT 12", (asset_id,)).fetchall()
            if user.get("role") in ("service_manager", "technician") and not user.get("is_platform_admin"):
                rows = [r for r in rows if r["service_company_id"] in (None, user.get("service_company_id"))]
            return {"images": [dict(r) for r in rows]}
        return run(action)

    @app.put("/station-assets/{asset_id}/details")
    def details(asset_id: int, d: AssetDetails, user: dict = Depends(get_current_user)):
        if user.get("role") != "station_manager":
            raise HTTPException(403, "فقط مدیر جایگاه مجاز است.")
        def action(c):
            asset_for(c, asset_id, user)
            if d.type_id and not c.execute("SELECT 1 FROM equipment_types WHERE id=? AND is_active=1", (d.type_id,)).fetchone():
                raise HTTPException(422, "نوع تجهیز نامعتبر است.")
            values = d.model_dump()
            c.execute(f"UPDATE station_assets SET {','.join(k + '=?' for k in values)} WHERE id=?", (*values.values(), asset_id))
            return {"message": "مشخصات ثبت شد."}
        return run(action)

    @app.get("/equipment/assets")
    def assets(station_id: str | None = None, user: dict = Depends(get_current_user)):
        def action(c):
            result = []
            for row in visible_assets(c, user):
                if station_id and row["station_id"] != station_id:
                    continue
                states = [f["workflow_status"] for f in asset_faults(c, row["id"])]
                kind = c.execute("""SELECT t.name AS type_name, k.id AS category_id, k.name AS category_name, k.code AS category_code FROM equipment_types t
                    JOIN equipment_categories k ON k.id=t.category_id WHERE t.id=?""", (row["type_id"],)).fetchone()
                result.append({**dict(row), **(dict(kind) if kind else {}), "health": health(row["status"], states)})
            return {"assets": result}
        return run(action)

    @app.get("/equipment/assets/{asset_id}/history")
    def history(asset_id: int, user: dict = Depends(get_current_user)):
        def action(c):
            if asset_id not in [r["id"] for r in visible_assets(c, user)]:
                raise HTTPException(404, "تجهیز پیدا نشد.")
            faults = asset_faults(c, asset_id)
            if user.get("role") in ("service_manager", "technician") and not user.get("is_platform_admin"):
                faults = [f for f in faults if f["service_company_id"] == user.get("service_company_id")]
            records = c.execute("""SELECT r.service_date, r.result, r.notes, t.service_company_id FROM maintenance_records r
                LEFT JOIN technicians t ON t.id=r.technician_id WHERE r.asset_id=? ORDER BY r.id DESC""", (asset_id,)).fetchall()
            parts = c.execute("SELECT name, quantity, created_at, service_company_id FROM asset_parts WHERE asset_id=? ORDER BY id DESC", (asset_id,)).fetchall()
            if user.get("role") in ("service_manager", "technician") and not user.get("is_platform_admin"):
                records = [r for r in records if r["service_company_id"] == user.get("service_company_id")]
                parts = [r for r in parts if r["service_company_id"] == user.get("service_company_id")]
            reports = c.execute("SELECT * FROM repair_reports WHERE asset_id=? ORDER BY id DESC", (asset_id,)).fetchall()
            if user.get("role") in ("service_manager", "technician") and not user.get("is_platform_admin"):
                reports = [r for r in reports if r["service_company_id"] == user.get("service_company_id")]
            plans = [{"equipment_type": r["equipment_type"], "next_service_date": r["next_service_date"],
                      "status": plan_status(r["is_active"], r["next_service_date"], date.today())}
                     for r in c.execute("SELECT * FROM maintenance_plans WHERE asset_id=?", (asset_id,)).fetchall()]
            changes = c.execute("SELECT event, created_at, service_company_id FROM equipment_history WHERE asset_id=? ORDER BY id DESC", (asset_id,)).fetchall()
            if user.get("role") in ("service_manager", "technician") and not user.get("is_platform_admin"):
                changes = [r for r in changes if r["service_company_id"] in (None, user.get("service_company_id"))]
            return {"plans": plans, "changes": [dict(r) for r in changes], "reports": [dict(r) for r in reports], "faults": [dict(f) for f in faults], "services": [dict(r) for r in records], "parts": [dict(r) for r in parts]}
        return run(action)

    @app.post("/equipment/assets/{asset_id}/parts", status_code=201)
    def add_part(asset_id: int, d: PartData, user: dict = Depends(get_current_user)):
        if user.get("role") not in ("station_manager", "technician"):
            raise HTTPException(403, "دسترسی مجاز نیست.")
        def action(c):
            if asset_id not in [r["id"] for r in visible_assets(c, user)]:
                raise HTTPException(404, "تجهیز پیدا نشد.")
            c.execute("INSERT INTO asset_parts(asset_id,name,quantity,service_company_id,created_by) VALUES(?,?,?,?,?)",
                      (asset_id, d.name.strip(), d.quantity, user.get("service_company_id"), user.get("id")))
            return {"message": "قطعه ثبت شد."}
        return run(action)

    @app.post("/equipment/assets/{asset_id}/reports", status_code=201)
    def add_report(asset_id: int, d: RepairReport, user: dict = Depends(get_current_user)):
        if user.get("role") != "technician":
            raise HTTPException(403, "فقط تکنسین مجاز است.")
        def action(c):
            fault = c.execute("""SELECT r.id FROM fault_reports r JOIN fault_assignments f ON f.fault_id=r.id
                WHERE r.asset_id=? AND f.technician_id=? AND f.ended_at IS NULL AND r.status!='COMPLETED'
                ORDER BY r.id DESC""", (asset_id, user.get("technician_id"))).fetchone()
            if not fault:
                raise HTTPException(404, "مأموریت بازی برای این تجهیز ندارید.")
            c.execute("""INSERT INTO repair_reports(asset_id,fault_id,technician_id,service_company_id,operations,test_result,final_status,next_service_note)
                VALUES(?,?,?,?,?,?,?,?)""", (asset_id, fault["id"], user.get("technician_id"), user.get("service_company_id"),
                d.operations, d.test_result, d.final_status, d.next_service_note))
            for part in d.parts:
                c.execute("INSERT INTO asset_parts(asset_id,name,quantity,service_company_id,created_by) VALUES(?,?,?,?,?)",
                          (asset_id, part.name.strip(), part.quantity, user.get("service_company_id"), user.get("id")))
            submitted = submit_report_for_confirmation(c, fault["id"], d, user)
            return {"message": "گزارش تعمیر ثبت و برای تأیید مدیر جایگاه ارسال شد." if submitted else "گزارش تعمیر ثبت شد.",
                    "fault_id": fault["id"]}
        return run(action)

    @app.put("/maintenance/plans/{plan_id}/asset", dependencies=[Depends(require_subscription_feature("maintenance"))])
    def link_plan(plan_id: int, d: AssetLink, user: dict = Depends(get_current_user)):
        if user.get("role") not in ("station_manager", "service_manager"):
            raise HTTPException(403, "دسترسی مجاز نیست.")
        def action(c):
            asset = asset_for(c, d.asset_id, user)
            cur = c.execute("UPDATE maintenance_plans SET asset_id=? WHERE id=? AND station_id=?", (d.asset_id, plan_id, asset["station_id"]))
            if not cur.rowcount:
                raise HTTPException(404, "برنامه سرویس در این جایگاه پیدا نشد.")
            return {"message": "برنامه به تجهیز متصل شد."}
        return run(action)

    @app.put("/faults/{fault_id}/asset")
    def link(fault_id: int, d: AssetLink, user: dict = Depends(get_current_user)):
        if user.get("role") not in ("station_manager", "station_operator"):
            raise HTTPException(403, "دسترسی مجاز نیست.")
        def action(c):
            asset = asset_for(c, d.asset_id, user)
            if asset["status"] in ("INACTIVE", "OUT_OF_SERVICE"):
                raise HTTPException(422, "این تجهیز غیرفعال است.")
            cur = c.execute("UPDATE fault_reports SET asset_id=? WHERE id=? AND station_id=?", (d.asset_id, fault_id, asset["station_id"]))
            if not cur.rowcount:
                raise HTTPException(404, "خرابی در این جایگاه پیدا نشد.")
            return {"message": "خرابی به تجهیز متصل شد."}
        return run(action)
