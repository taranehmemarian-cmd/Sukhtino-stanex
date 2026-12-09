
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from datetime import datetime, timedelta
from pathlib import Path
from fastapi.responses import FileResponse
from typing import Literal
from .database import get_connection
from zoneinfo import ZoneInfo
from fastapi.staticfiles import StaticFiles
import jwt

from fastapi import Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from .security import (
    verify_password,
    create_access_token,
    decode_access_token
)

app = FastAPI(
    title="SookhtYar API",
    description="Fuel Station Service Management",
    version="1.0.0"
)

IRAN_TZ = ZoneInfo("Asia/Tehran")

def iran_now():
    return datetime.now(IRAN_TZ).isoformat(timespec="seconds")

# =========================================================
# تابع مشترک ثبت اعلان
# =========================================================


def create_notification(
    connection,
    notification_type: str,
    title: str,
    message: str,
    related_type: str = None,
    related_id: int = None
):
    connection.execute("""
        INSERT INTO notifications (
            notification_type,
            title,
            message,
            related_type,
            related_id,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        notification_type,
        title,
        message,
        related_type,
        related_id,
        iran_now()
    ))

    
# =========================================================
# ایجاد و بررسی ساختار دیتابیس
# =========================================================


def initialize_database():
    connection = get_connection()

    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS fault_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                station_id TEXT NOT NULL,
                equipment_type TEXT NOT NULL,
                description TEXT NOT NULL,
                affected_area TEXT,
                is_safety_risk INTEGER NOT NULL DEFAULT 0,
                priority TEXT NOT NULL DEFAULT 'عادی',
                priority_reason TEXT,
                status TEXT NOT NULL DEFAULT 'NEW',
                created_at TEXT NOT NULL
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS fault_status_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fault_id INTEGER NOT NULL,
                old_status TEXT,
                new_status TEXT NOT NULL,
                changed_at TEXT NOT NULL,
                FOREIGN KEY (fault_id)
                    REFERENCES fault_reports(id)
                    ON DELETE CASCADE
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS technicians (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                phone TEXT,
                specialty TEXT,
                is_active INTEGER NOT NULL DEFAULT 1
            )
        """)

        # جدول کاربران و سطح دسترسی
        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                full_name TEXT NOT NULL,
                role TEXT NOT NULL
                    CHECK (role IN ('manager', 'operator', 'technician')),
                technician_id INTEGER UNIQUE,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                FOREIGN KEY (technician_id)
                    REFERENCES technicians(id)
                    ON DELETE RESTRICT,
                CHECK (
                    (role = 'technician' AND technician_id IS NOT NULL)
                    OR
                    (role != 'technician' AND technician_id IS NULL)
                )
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS fault_assignments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fault_id INTEGER NOT NULL,
                technician_id INTEGER NOT NULL,
                assigned_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                ended_at TEXT,
                notes TEXT,
                FOREIGN KEY (fault_id)
                    REFERENCES fault_reports(id)
                    ON DELETE CASCADE,
                FOREIGN KEY (technician_id)
                    REFERENCES technicians(id)
                    ON DELETE RESTRICT
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS repair_actions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fault_id INTEGER NOT NULL,
                technician_id INTEGER NOT NULL,
                action_description TEXT NOT NULL,
                performed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                notes TEXT,
                FOREIGN KEY (fault_id)
                    REFERENCES fault_reports(id)
                    ON DELETE CASCADE,
                FOREIGN KEY (technician_id)
                    REFERENCES technicians(id)
                    ON DELETE RESTRICT
            )
        """)

        # برنامه‌های سرویس و نگهداری پیشگیرانه
        connection.execute("""
            CREATE TABLE IF NOT EXISTS maintenance_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                station_id TEXT NOT NULL,
                equipment_type TEXT NOT NULL,
                interval_days INTEGER NOT NULL CHECK (interval_days > 0),
                last_service_date TEXT,
                next_service_date TEXT NOT NULL,
                description TEXT,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (station_id)
                    REFERENCES stations(station_id)
                    ON DELETE RESTRICT
            )
        """)

        # سوابق سرویس‌های انجام‌شده
        connection.execute("""
            CREATE TABLE IF NOT EXISTS maintenance_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plan_id INTEGER NOT NULL,
                technician_id INTEGER,
                service_date TEXT NOT NULL,
                result TEXT NOT NULL,
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (plan_id)
                    REFERENCES maintenance_plans(id)
                    ON DELETE RESTRICT,
                FOREIGN KEY (technician_id)
                    REFERENCES technicians(id)
                    ON DELETE SET NULL
            )
        """)

        # جدول اعلان‌ها
        connection.execute("""
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                notification_type TEXT NOT NULL,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                related_type TEXT,
                related_id INTEGER,
                is_read INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # ایندکس‌های برنامه سرویس
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_maintenance_station
            ON maintenance_plans(station_id)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_maintenance_due_date
            ON maintenance_plans(next_service_date)
        """)

        # بررسی ستون‌های جدول خرابی
        columns = [
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(fault_reports)"
            ).fetchall()
        ]

        if "priority" not in columns:
            connection.execute("""
                ALTER TABLE fault_reports
                ADD COLUMN priority TEXT NOT NULL DEFAULT 'عادی'
            """)

        if "priority_reason" not in columns:
            connection.execute("""
                ALTER TABLE fault_reports
                ADD COLUMN priority_reason TEXT
            """)

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


initialize_database()



initialize_database()


# =========================================================
# مدل‌های اطلاعاتی
# =========================================================


class FaultReport(BaseModel):
    station_id: str
    equipment_type: str
    description: str = Field(min_length=5)

    # اولویت توسط کاربر انتخاب می‌شود.
    priority: Literal["فوری", "متوسط", "عادی"]

    affected_area: str = ""
    is_safety_risk: bool = False

class LoginRequest(BaseModel):
    username: str
    password: str

class FaultStatusUpdate(BaseModel):
    status: Literal["NEW", "IN_PROGRESS", "COMPLETED"]


class TechnicianCreate(BaseModel):
    full_name: str = Field(min_length=2)
    phone: str | None = None
    specialty: str | None = None


class TechnicianUpdate(BaseModel):
    full_name: str = Field(min_length=2)
    phone: str | None = None
    specialty: str | None = None


class FaultAssignmentCreate(BaseModel):
    technician_id: int
    notes: str | None = None


class RepairActionCreate(BaseModel):
    technician_id: int
    action_description: str = Field(min_length=5)
    notes: str | None = None


class MaintenancePlanCreate(BaseModel):
    station_id: str = Field(min_length=1)
    equipment_type: str = Field(min_length=2)
    interval_days: int = Field(gt=0, le=3650)
    last_service_date: str | None = None
    next_service_date: str
    description: str | None = None


class MaintenancePlanUpdate(BaseModel):
    equipment_type: str = Field(min_length=2)
    interval_days: int = Field(gt=0, le=3650)
    last_service_date: str | None = None
    next_service_date: str
    description: str | None = None


class MaintenanceRecordCreate(BaseModel):
    technician_id: int | None = None
    service_date: str
    result: str = Field(min_length=2)
    notes: str | None = None


class StationCreate(BaseModel):
    station_id: str = Field(min_length=1)
    station_name: str = Field(min_length=2)
    city_or_district: str | None = None
    county: str | None = None
    address_or_location_code: str | None = None
    fuel_types: str | None = None
    phone: str | None = None
    verification_status: str | None = None
    source: str | None = None


class StationUpdate(BaseModel):
    station_name: str = Field(min_length=2)
    city_or_district: str | None = None
    county: str | None = None
    address_or_location_code: str | None = None
    fuel_types: str | None = None
    phone: str | None = None
    verification_status: str | None = None
    source: str | None = None


# =========================================================
# الگوریتم قانون‌محور تعیین اولویت خرابی
# =========================================================

def normalize_text(value: str) -> str:
    """
    یکسان‌سازی برخی حروف عربی و فارسی
    برای بهتر شدن تشخیص عبارت‌ها.
    """

    value = value.strip().lower()

    replacements = {
        "ي": "ی",
        "ك": "ک",
        "ۀ": "ه",
        "ة": "ه",
        "\u200c": " ",
    }

    for old, new in replacements.items():
        value = value.replace(old, new)

    return " ".join(value.split())


def determine_fault_priority(report: FaultReport):
    """
    تعیین خودکار اولویت خرابی.

    خروجی:
        priority
        priority_reason
    """

    description = normalize_text(report.description)
    equipment = normalize_text(report.equipment_type)

    text = f"{equipment} {description}"

    # خطرهای ایمنی
    safety_keywords = [
        "نشت گاز",
        "نشتی گاز",
        "بوی گاز",
        "آتش سوزی",
        "حریق",
        "انفجار",
        "جرقه",
        "برق گرفتگی",
        "اتصال کوتاه",
        "سیم لخت",
        "نشت سوخت",
        "نشتی سوخت",
        "بوی شدید سوخت",
    ]

    # اختلال‌های جدی
    urgent_keywords = [
        "از کار افتاده",
        "کاملا از کار افتاده",
        "قطع کامل",
        "توقف کامل",
        "سوخت رسانی متوقف",
        "سوخت رسانی قطع",
        "کار نمی کند",
        "کار نمی‌کند",
        "خرابی کامل",
        "توقف فعالیت جایگاه",
    ]

    # اختلال‌های متوسط
    medium_keywords = [
        "اختلال",
        "عملکرد نامناسب",
        "کاهش فشار",
        "کاهش سرعت",
        "صدای غیرعادی",
        "خطای دستگاه",
        "روشن نمی شود",
        "روشن نمی‌شود",
        "عملکرد ناقص",
        "نوسان",
    ]

    # خطر ایمنی اعلام‌شده توسط گزارش‌دهنده
    if report.is_safety_risk:
        return (
            "فوری",
            "خطر ایمنی توسط گزارش‌دهنده اعلام شده است."
        )

    # بررسی عبارت‌های مربوط به خطر ایمنی
    for keyword in safety_keywords:
        if keyword in text:
            return (
                "فوری",
                f"نشانه احتمالی خطر ایمنی شناسایی شد: {keyword}"
            )

    # بررسی اختلال جدی
    for keyword in urgent_keywords:
        if keyword in text:
            return (
                "فوری",
                f"نشانه اختلال جدی شناسایی شد: {keyword}"
            )

    # بررسی اختلال متوسط
    for keyword in medium_keywords:
        if keyword in text:
            return (
                "متوسط",
                f"نشانه اختلال عملکردی شناسایی شد: {keyword}"
            )

    # اولویت پیش‌فرض
    return (
        "عادی",
        "نشانه مشخصی از خطر ایمنی یا اختلال جدی شناسایی نشد."
    )


# سیستم احراز هویت
security_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security_scheme)
):
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="لطفاً ابتدا وارد سیستم شوید."
        )

    try:
        payload = decode_access_token(credentials.credentials)
        user_id = int(payload["sub"])

    except (jwt.InvalidTokenError, ValueError, KeyError, TypeError):
        raise HTTPException(
            status_code=401,
            detail="توکن نامعتبر یا منقضی شده است."
        )

    connection = get_connection()

    try:
        user = connection.execute(
            """
            SELECT id, username, full_name, role, technician_id, is_active
            FROM users
            WHERE id = ?
            """,
            (user_id,)
        ).fetchone()

        if user is None or not user["is_active"]:
            raise HTTPException(
                status_code=401,
                detail="حساب کاربری غیرفعال است یا وجود ندارد."
            )

        return dict(user)

    finally:
        connection.close()


# بررسی مجاز بودن نقش کاربر
def require_roles(*allowed_roles: str):

    def role_checker(
        current_user: dict = Depends(get_current_user)
    ):
        if current_user["role"] not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail="شما اجازه دسترسی به این بخش را ندارید."
            )

        return current_user

    return role_checker

@app.get("/manager-only")
def manager_only(
    current_user: dict = Depends(require_roles("manager"))
):
    return {
        "message": "دسترسی مدیر تأیید شد."
    }

@app.post("/auth/login")
def login(data: LoginRequest):
    connection = get_connection()

    try:
        user = connection.execute(
            """
            SELECT *
            FROM users
            WHERE username = ?
            """,
            (data.username,)
        ).fetchone()

        if user is None or not user["is_active"]:
            raise HTTPException(
                status_code=401,
                detail="نام کاربری یا رمز عبور اشتباه است."
            )

        if not verify_password(
            data.password,
            user["password_hash"]
        ):
            raise HTTPException(
                status_code=401,
                detail="نام کاربری یا رمز عبور اشتباه است."
            )

        token = create_access_token(
            user["id"],
            user["role"]
        )

        return {
            "message": "ورود موفقیت‌آمیز بود.",
            "access_token": token,
            "token_type": "bearer",
            "user": {
                "id": user["id"],
                "username": user["username"],
                "full_name": user["full_name"],
                "role": user["role"],
                "technician_id": user["technician_id"]
            }
        }

    finally:
        connection.close()


@app.get("/auth/me")
def get_my_profile(
    current_user: dict = Depends(get_current_user)
):
    return current_user


# =========================================================
# صفحه اصلی سامانه
# =========================================================

@app.get("/")
def home():
    html_path = Path(__file__).resolve().parent.parent / "index.html"
    return FileResponse(html_path)



# =========================================================
# مدیریت جایگاه‌ها
# =========================================================

# مشاهده فهرست جایگاه‌های فعال
@app.get("/stations")
def get_stations(
    current_user: dict = Depends(
        require_roles("manager", "operator", "technician")
    )
):
    connection = get_connection()

    try:
        cursor = connection.execute("""
            SELECT *
            FROM stations
            WHERE is_active = 1
            ORDER BY station_name
        """)

        stations = [dict(row) for row in cursor.fetchall()]

        return {
            "total": len(stations),
            "stations": stations
        }

    finally:
        connection.close()


# ثبت جایگاه جدید - فقط مدیر
@app.post("/stations", status_code=201)
def create_station(
    station: StationCreate,
    current_user: dict = Depends(require_roles("manager"))
):
    connection = get_connection()

    try:
        existing = connection.execute("""
            SELECT id
            FROM stations
            WHERE station_id = ?
        """, (station.station_id,)).fetchone()

        if existing is not None:
            raise HTTPException(
                status_code=400,
                detail="Station ID already exists"
            )

        cursor = connection.execute("""
            INSERT INTO stations (
                station_id,
                station_name,
                city_or_district,
                county,
                address_or_location_code,
                fuel_types,
                phone,
                verification_status,
                source,
                is_active
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
        """, (
            station.station_id,
            station.station_name.strip(),
            station.city_or_district,
            station.county,
            station.address_or_location_code,
            station.fuel_types,
            station.phone,
            station.verification_status,
            station.source
        ))

        connection.commit()

        return {
            "message": "Station created successfully",
            "id": cursor.lastrowid,
            "station_id": station.station_id
        }

    finally:
        connection.close()


# مشاهده جزئیات جایگاه فعال
@app.get("/stations/{station_id}")
def get_station(
    station_id: str,
    current_user: dict = Depends(
        require_roles("manager", "operator", "technician")
    )
):
    connection = get_connection()

    try:
        station = connection.execute("""
            SELECT *
            FROM stations
            WHERE station_id = ?
              AND is_active = 1
        """, (station_id,)).fetchone()

        if station is None:
            raise HTTPException(
                status_code=404,
                detail="Station not found"
            )

        return dict(station)

    finally:
        connection.close()


# ویرایش جایگاه - فقط مدیر
@app.put("/stations/{station_id}")
def update_station(
    station_id: str,
    station: StationUpdate,
    current_user: dict = Depends(require_roles("manager"))
):
    connection = get_connection()

    try:
        existing = connection.execute("""
            SELECT id
            FROM stations
            WHERE station_id = ?
        """, (station_id,)).fetchone()

        if existing is None:
            raise HTTPException(
                status_code=404,
                detail="Station not found"
            )

        connection.execute("""
            UPDATE stations
            SET
                station_name = ?,
                city_or_district = ?,
                county = ?,
                address_or_location_code = ?,
                fuel_types = ?,
                phone = ?,
                verification_status = ?,
                source = ?
            WHERE station_id = ?
        """, (
            station.station_name.strip(),
            station.city_or_district,
            station.county,
            station.address_or_location_code,
            station.fuel_types,
            station.phone,
            station.verification_status,
            station.source,
            station_id
        ))

        connection.commit()

        return {
            "message": "Station updated successfully",
            "station_id": station_id
        }

    finally:
        connection.close()


# غیرفعال‌سازی جایگاه - فقط مدیر
# این مسیر به‌جای حذف دائمی، is_active را صفر می‌کند.
@app.delete("/stations/{station_id}")
def deactivate_station(
    station_id: str,
    current_user: dict = Depends(require_roles("manager"))
):
    connection = get_connection()

    try:
        station = connection.execute("""
            SELECT id, is_active
            FROM stations
            WHERE station_id = ?
        """, (station_id,)).fetchone()

        if station is None:
            raise HTTPException(
                status_code=404,
                detail="Station not found"
            )

        if station["is_active"] == 0:
            raise HTTPException(
                status_code=400,
                detail="Station is already inactive"
            )

        connection.execute("""
            UPDATE stations
            SET is_active = 0
            WHERE station_id = ?
        """, (station_id,))

        connection.commit()

        return {
            "message": "Station deactivated successfully",
            "station_id": station_id,
            "is_active": 0
        }

    finally:
        connection.close()


# فعال‌سازی مجدد جایگاه - فقط مدیر
@app.patch("/stations/{station_id}/activate")
def activate_station(
    station_id: str,
    current_user: dict = Depends(require_roles("manager"))
):
    connection = get_connection()

    try:
        station = connection.execute("""
            SELECT id, is_active
            FROM stations
            WHERE station_id = ?
        """, (station_id,)).fetchone()

        if station is None:
            raise HTTPException(
                status_code=404,
                detail="Station not found"
            )

        if station["is_active"] == 1:
            raise HTTPException(
                status_code=400,
                detail="Station is already active"
            )

        connection.execute("""
            UPDATE stations
            SET is_active = 1
            WHERE station_id = ?
        """, (station_id,))

        connection.commit()

        return {
            "message": "Station activated successfully",
            "station_id": station_id,
            "is_active": 1
        }

    finally:
        connection.close()



# =========================================================
# مدیریت درخواست‌های خرابی
# =========================================================


@app.post("/faults", status_code=201)
def create_fault(report: FaultReport):
    connection = get_connection()
    try:
        station = connection.execute(
            """
            SELECT station_id, station_name
            FROM stations
            WHERE station_id = ?
            """,
            (report.station_id,)
        ).fetchone()

        if station is None:
            raise HTTPException(
                status_code=404,
                detail="Station not found"
            )

        # دریافت اولویت انتخاب‌شده توسط کاربر
        priority = report.priority
        priority_reason = "اولویت توسط گزارش‌دهنده انتخاب شده است."

        created_at = iran_now()
        cursor = connection.execute("""
            INSERT INTO fault_reports (
                station_id,
                equipment_type,
                description,
                affected_area,
                is_safety_risk,
                priority,
                priority_reason,
                status,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            report.station_id,
            report.equipment_type,
            report.description,
            report.affected_area,
            int(report.is_safety_risk),
            priority,
            priority_reason,
            "NEW",
            created_at
        ))

        fault_id = cursor.lastrowid

        # بررسی ریسک ایمنی و ایجاد اعلان
        if report.is_safety_risk:
            create_notification(
                connection=connection,
                notification_type="urgent_fault",
                title="هشدار ایمنی فوری",
                message=(
                    f"هشدار ایمنی برای جایگاه {station['station_name']}! "
                    f"خرابی تجهیز {report.equipment_type} "
                    f"دارای ریسک ایمنی گزارش شده است. "
                    f"اولویت انتخابی: {priority}"
                ),
                related_type="fault",
                related_id=fault_id
            )

        # اگر ریسک ایمنی ندارد ولی اولویت فوری است
        elif priority == "فوری":
            create_notification(
                connection=connection,
                notification_type="urgent_fault",
                title="ثبت خرابی فوری",
                message=(
                    f"برای جایگاه {station['station_name']} "
                    f"خرابی فوری در تجهیز {report.equipment_type} "
                    f"ثبت شده است."
                ),
                related_type="fault",
                related_id=fault_id
            )

        connection.commit()

        return {
            "message": "Fault report registered successfully",
            "fault_id": fault_id,
            "status": "NEW",
            "priority": priority,
            "priority_reason": priority_reason,
            "is_safety_risk": report.is_safety_risk,
            "created_at": created_at
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()





@app.get("/faults")
def get_faults():
    connection = get_connection()
    try:
        cursor = connection.execute("""
            SELECT
                fr.*,
                s.station_name,
                s.city_or_district,
                t.id AS technician_id,
                t.full_name AS technician_name
            FROM fault_reports AS fr
            LEFT JOIN stations AS s
                ON fr.station_id = s.station_id
            LEFT JOIN fault_assignments AS fa
                ON fr.id = fa.fault_id
                AND fa.ended_at IS NULL
            LEFT JOIN technicians AS t
                ON fa.technician_id = t.id
            ORDER BY fr.id DESC
        """)

        faults = [dict(row) for row in cursor.fetchall()]

        return {
            "total": len(faults),
            "faults": faults
        }

    finally:
        connection.close()




@app.patch("/faults/{fault_id}/status")
def update_fault_status(
    fault_id: int,
    update: FaultStatusUpdate
):
    connection = get_connection()

    try:
        fault = connection.execute("""
            SELECT
                fault_reports.id,
                fault_reports.status,
                fault_reports.equipment_type,
                stations.station_name
            FROM fault_reports
            JOIN stations
                ON fault_reports.station_id = stations.station_id
            WHERE fault_reports.id = ?
        """, (fault_id,)).fetchone()

        if fault is None:
            raise HTTPException(
                status_code=404,
                detail="Fault report not found"
            )

        old_status = fault["status"]
        new_status = update.status

        if old_status == new_status:
            raise HTTPException(
                status_code=400,
                detail="Fault report already has this status"
            )

        if old_status == "COMPLETED":
            raise HTTPException(
                status_code=400,
                detail="Completed fault reports cannot be changed"
            )

        connection.execute("""
            UPDATE fault_reports
            SET status = ?
            WHERE id = ?
        """, (
            new_status,
            fault_id
        ))

        connection.execute("""
            INSERT INTO fault_status_history (
                fault_id,
                old_status,
                new_status,
                changed_at
            )
            VALUES (?, ?, ?, datetime('now'))
        """, (
            fault_id,
            old_status,
            new_status
        ))

        status_labels = {
            "NEW": "در انتظار",
            "IN_PROGRESS": "در حال تعمیر",
            "COMPLETED": "تکمیل شده"
        }

        create_notification(
            connection=connection,
            notification_type="fault_status_changed",
            title="تغییر وضعیت خرابی",
            message=(
                f"وضعیت خرابی تجهیز {fault['equipment_type']} "
                f"در جایگاه {fault['station_name']} "
                f"از «{status_labels.get(old_status, old_status)}» "
                f"به «{status_labels.get(new_status, new_status)}» تغییر کرد."
            ),
            related_type="fault",
            related_id=fault_id
        )

        connection.commit()

        return {
            "message": "Fault status updated successfully",
            "fault_id": fault_id,
            "old_status": old_status,
            "new_status": new_status
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()



@app.get("/faults/{fault_id}/history")
def get_fault_history(fault_id: int):
    connection = get_connection()

    try:
        fault = connection.execute(
            "SELECT id FROM fault_reports WHERE id = ?",
            (fault_id,)
        ).fetchone()

        if fault is None:
            raise HTTPException(
                status_code=404,
                detail="Fault report not found"
            )

        history = connection.execute("""
            SELECT
                id,
                fault_id,
                old_status,
                new_status,
                changed_at
            FROM fault_status_history
            WHERE fault_id = ?
            ORDER BY id ASC
        """, (fault_id,)).fetchall()

        return {
            "fault_id": fault_id,
            "history": [dict(row) for row in history]
        }

    finally:
        connection.close()



# =========================================================
# مدیریت تعمیرکاران
# =========================================================

# ثبت تعمیرکار - فقط مدیر
@app.post("/technicians")
def create_technician(
    technician: TechnicianCreate,
    current_user: dict = Depends(require_roles("manager"))
):
    connection = get_connection()

    try:
        cursor = connection.execute("""
            INSERT INTO technicians (
                full_name,
                phone,
                specialty
            )
            VALUES (?, ?, ?)
        """, (
            technician.full_name.strip(),
            technician.phone,
            technician.specialty
        ))

        connection.commit()

        return {
            "message": "Technician created successfully",
            "technician_id": cursor.lastrowid
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# مشاهده فهرست تعمیرکاران - مدیر و اپراتور
@app.get("/technicians")
def get_technicians(
    current_user: dict = Depends(
        require_roles("manager", "operator")
    )
):
    connection = get_connection()

    try:
        technicians = connection.execute("""
            SELECT *
            FROM technicians
            ORDER BY id DESC
        """).fetchall()

        return [dict(row) for row in technicians]

    finally:
        connection.close()


# مشاهده جزئیات تعمیرکار - مدیر و اپراتور
@app.get("/technicians/{technician_id}")
def get_technician(
    technician_id: int,
    current_user: dict = Depends(
        require_roles("manager", "operator")
    )
):
    connection = get_connection()

    try:
        technician = connection.execute("""
            SELECT *
            FROM technicians
            WHERE id = ?
        """, (technician_id,)).fetchone()

        if technician is None:
            raise HTTPException(
                status_code=404,
                detail="Technician not found"
            )

        return dict(technician)

    finally:
        connection.close()


# ویرایش تعمیرکار - فقط مدیر
@app.put("/technicians/{technician_id}")
def update_technician(
    technician_id: int,
    technician: TechnicianUpdate,
    current_user: dict = Depends(require_roles("manager"))
):
    connection = get_connection()

    try:
        existing = connection.execute("""
            SELECT id
            FROM technicians
            WHERE id = ?
        """, (technician_id,)).fetchone()

        if existing is None:
            raise HTTPException(
                status_code=404,
                detail="Technician not found"
            )

        connection.execute("""
            UPDATE technicians
            SET
                full_name = ?,
                phone = ?,
                specialty = ?
            WHERE id = ?
        """, (
            technician.full_name.strip(),
            technician.phone,
            technician.specialty,
            technician_id
        ))

        connection.commit()

        return {
            "message": "Technician updated successfully",
            "technician_id": technician_id
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# غیرفعال‌سازی تعمیرکار - فقط مدیر
@app.patch("/technicians/{technician_id}/deactivate")
def deactivate_technician(
    technician_id: int,
    current_user: dict = Depends(require_roles("manager"))
):
    connection = get_connection()

    try:
        technician = connection.execute("""
            SELECT id, is_active
            FROM technicians
            WHERE id = ?
        """, (technician_id,)).fetchone()

        if technician is None:
            raise HTTPException(
                status_code=404,
                detail="Technician not found"
            )

        if technician["is_active"] == 0:
            raise HTTPException(
                status_code=400,
                detail="Technician is already inactive"
            )

        connection.execute("""
            UPDATE technicians
            SET is_active = 0
            WHERE id = ?
        """, (technician_id,))

        connection.commit()

        return {
            "message": "Technician deactivated successfully",
            "technician_id": technician_id
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# فعال‌سازی مجدد تعمیرکار - فقط مدیر
@app.patch("/technicians/{technician_id}/activate")
def activate_technician(
    technician_id: int,
    current_user: dict = Depends(require_roles("manager"))
):
    connection = get_connection()

    try:
        technician = connection.execute("""
            SELECT id, is_active
            FROM technicians
            WHERE id = ?
        """, (technician_id,)).fetchone()

        if technician is None:
            raise HTTPException(
                status_code=404,
                detail="Technician not found"
            )

        if technician["is_active"] == 1:
            raise HTTPException(
                status_code=400,
                detail="Technician is already active"
            )

        connection.execute("""
            UPDATE technicians
            SET is_active = 1
            WHERE id = ?
        """, (technician_id,))

        connection.commit()

        return {
            "message": "Technician activated successfully",
            "technician_id": technician_id
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


@app.patch("/technicians/{technician_id}/activate")
def activate_technician(technician_id: int):
    connection = get_connection()

    try:
        technician = connection.execute("""
            SELECT id, is_active
            FROM technicians
            WHERE id = ?
        """, (technician_id,)).fetchone()

        if technician is None:
            raise HTTPException(
                status_code=404,
                detail="Technician not found"
            )

        if technician["is_active"] == 1:
            raise HTTPException(
                status_code=400,
                detail="Technician is already active"
            )

        connection.execute("""
            UPDATE technicians
            SET is_active = 1
            WHERE id = ?
        """, (technician_id,))

        connection.commit()

        return {
            "message": "Technician activated successfully",
            "technician_id": technician_id
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# =========================================================
# تخصیص تعمیرکار و اقدامات تعمیراتی
# =========================================================


@app.post("/faults/{fault_id}/assign")
def assign_technician(
    fault_id: int,
    assignment: FaultAssignmentCreate
):
    connection = get_connection()

    try:
        fault = connection.execute("""
            SELECT
                fr.id,
                fr.status,
                fr.station_id,
                fr.equipment_type,
                s.station_name
            FROM fault_reports fr
            LEFT JOIN stations s
                ON fr.station_id = s.station_id
            WHERE fr.id = ?
        """, (fault_id,)).fetchone()

        if fault is None:
            raise HTTPException(
                status_code=404,
                detail="Fault report not found"
            )

        if fault["status"] == "COMPLETED":
            raise HTTPException(
                status_code=400,
                detail="Completed fault reports cannot be assigned"
            )

        technician = connection.execute("""
            SELECT id, is_active, full_name
            FROM technicians
            WHERE id = ?
        """, (assignment.technician_id,)).fetchone()

        if technician is None:
            raise HTTPException(
                status_code=404,
                detail="Technician not found"
            )

        if technician["is_active"] == 0:
            raise HTTPException(
                status_code=400,
                detail="Inactive technicians cannot be assigned"
            )

        current_assignment = connection.execute("""
            SELECT id, technician_id
            FROM fault_assignments
            WHERE fault_id = ?
              AND ended_at IS NULL
        """, (fault_id,)).fetchone()

        if current_assignment is not None:
            if current_assignment["technician_id"] == assignment.technician_id:
                raise HTTPException(
                    status_code=400,
                    detail="Technician is already assigned to this fault"
                )

            connection.execute("""
                UPDATE fault_assignments
                SET ended_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (current_assignment["id"],))

        cursor = connection.execute("""
            INSERT INTO fault_assignments (
                fault_id,
                technician_id,
                notes
            )
            VALUES (?, ?, ?)
        """, (
            fault_id,
            assignment.technician_id,
            assignment.notes
        ))

        # ایجاد اعلان برای تخصیص تکنسین
        create_notification(
            connection=connection,
            notification_type="technician_assigned",
            title="تخصیص تکنسین به خرابی",
            message=(
                f"تکنسین {technician['full_name']} "
                f"برای رسیدگی به خرابی تجهیز "
                f"{fault['equipment_type']} "
                f"در جایگاه {fault['station_name']} تخصیص داده شد."
            ),
            related_type="fault",
            related_id=fault_id
        )

        connection.commit()

        return {
            "message": "Technician assigned successfully",
            "assignment_id": cursor.lastrowid,
            "fault_id": fault_id,
            "technician_id": assignment.technician_id
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()



@app.get("/faults/{fault_id}/assignments")
def get_fault_assignments(fault_id: int):
    connection = get_connection()

    try:
        fault = connection.execute("""
            SELECT id
            FROM fault_reports
            WHERE id = ?
        """, (fault_id,)).fetchone()

        if fault is None:
            raise HTTPException(
                status_code=404,
                detail="Fault report not found"
            )

        assignments = connection.execute("""
            SELECT
                fa.id,
                fa.fault_id,
                fa.technician_id,
                t.full_name AS technician_name,
                t.phone AS technician_phone,
                t.specialty,
                fa.assigned_at,
                fa.ended_at,
                fa.notes
            FROM fault_assignments AS fa
            JOIN technicians AS t
                ON fa.technician_id = t.id
            WHERE fa.fault_id = ?
            ORDER BY fa.id DESC
        """, (fault_id,)).fetchall()

        return [dict(row) for row in assignments]

    finally:
        connection.close()


@app.post("/faults/{fault_id}/actions")
def create_repair_action(
    fault_id: int,
    action: RepairActionCreate
):
    connection = get_connection()

    try:
        fault = connection.execute("""
            SELECT id, status
            FROM fault_reports
            WHERE id = ?
        """, (fault_id,)).fetchone()

        if fault is None:
            raise HTTPException(
                status_code=404,
                detail="Fault report not found"
            )

        if fault["status"] == "COMPLETED":
            raise HTTPException(
                status_code=400,
                detail="Completed fault reports cannot receive new actions"
            )

        assignment = connection.execute("""
            SELECT id
            FROM fault_assignments
            WHERE fault_id = ?
              AND technician_id = ?
              AND ended_at IS NULL
        """, (
            fault_id,
            action.technician_id
        )).fetchone()

        if assignment is None:
            raise HTTPException(
                status_code=400,
                detail="Technician is not currently assigned to this fault"
            )

        cursor = connection.execute("""
            INSERT INTO repair_actions (
                fault_id,
                technician_id,
                action_description,
                notes
            )
            VALUES (?, ?, ?, ?)
        """, (
            fault_id,
            action.technician_id,
            action.action_description.strip(),
            action.notes
        ))

        connection.commit()

        return {
            "message": "Repair action recorded successfully",
            "action_id": cursor.lastrowid,
            "fault_id": fault_id,
            "technician_id": action.technician_id
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


@app.get("/faults/{fault_id}/actions")
def get_repair_actions(fault_id: int):
    connection = get_connection()

    try:
        fault = connection.execute("""
            SELECT id
            FROM fault_reports
            WHERE id = ?
        """, (fault_id,)).fetchone()

        if fault is None:
            raise HTTPException(
                status_code=404,
                detail="Fault report not found"
            )

        actions = connection.execute("""
            SELECT
                ra.id,
                ra.fault_id,
                ra.technician_id,
                t.full_name AS technician_name,
                ra.action_description,
                ra.performed_at,
                ra.notes
            FROM repair_actions AS ra
            JOIN technicians AS t
                ON ra.technician_id = t.id
            WHERE ra.fault_id = ?
            ORDER BY ra.id DESC
        """, (fault_id,)).fetchall()

        return [dict(row) for row in actions]

    finally:
        connection.close()


# =========================================================
# گزارش‌ها و آمار عملکرد
# =========================================================

@app.get("/reports/summary")
def get_reports_summary():
    connection = get_connection()

    try:
        fault_stats = connection.execute("""
            SELECT
                COUNT(*) AS total_faults,

                SUM(CASE
                    WHEN status = 'NEW' THEN 1
                    ELSE 0
                END) AS new_faults,

                SUM(CASE
                    WHEN status = 'IN_PROGRESS' THEN 1
                    ELSE 0
                END) AS in_progress_faults,

                SUM(CASE
                    WHEN status = 'COMPLETED' THEN 1
                    ELSE 0
                END) AS completed_faults,

                SUM(CASE
                    WHEN priority = 'فوری' THEN 1
                    ELSE 0
                END) AS urgent_faults,

                SUM(CASE
                    WHEN priority = 'متوسط' THEN 1
                    ELSE 0
                END) AS medium_faults,

                SUM(CASE
                    WHEN priority = 'عادی' THEN 1
                    ELSE 0
                END) AS normal_faults,

                SUM(CASE
                    WHEN is_safety_risk = 1 THEN 1
                    ELSE 0
                END) AS safety_risk_faults

            FROM fault_reports
        """).fetchone()

        station_stats = connection.execute("""
            SELECT COUNT(*) AS total_stations
            FROM stations
        """).fetchone()

        technician_stats = connection.execute("""
            SELECT
                COUNT(*) AS total_technicians,
                SUM(CASE
                    WHEN is_active = 1 THEN 1
                    ELSE 0
                END) AS active_technicians
            FROM technicians
        """).fetchone()

        return {
            "faults": dict(fault_stats),
            "stations": dict(station_stats),
            "technicians": dict(technician_stats)
        }

    finally:
        connection.close()


@app.get("/reports/stations")
def get_stations_report():
    connection = get_connection()

    try:
        reports = connection.execute("""
            SELECT
                s.station_id,
                s.station_name,
                s.city_or_district,
                s.county,

                COUNT(f.id) AS total_faults,

                SUM(CASE
                    WHEN f.status = 'NEW' THEN 1
                    ELSE 0
                END) AS new_faults,

                SUM(CASE
                    WHEN f.status = 'IN_PROGRESS' THEN 1
                    ELSE 0
                END) AS in_progress_faults,

                SUM(CASE
                    WHEN f.status = 'COMPLETED' THEN 1
                    ELSE 0
                END) AS completed_faults,

                SUM(CASE
                    WHEN f.priority = 'فوری' THEN 1
                    ELSE 0
                END) AS urgent_faults,

                SUM(CASE
                    WHEN f.is_safety_risk = 1 THEN 1
                    ELSE 0
                END) AS safety_risk_faults

            FROM stations AS s

            LEFT JOIN fault_reports AS f
                ON s.station_id = f.station_id

            GROUP BY
                s.station_id,
                s.station_name,
                s.city_or_district,
                s.county

            ORDER BY
                total_faults DESC,
                s.station_name ASC
        """).fetchall()

        return {
            "total_stations": len(reports),
            "stations": [dict(row) for row in reports]
        }

    finally:
        connection.close()


@app.get("/reports/technicians")
def get_technicians_report():
    connection = get_connection()

    try:
        reports = connection.execute("""
            SELECT
                t.id AS technician_id,
                t.full_name,
                t.phone,
                t.specialty,
                t.is_active,

                (
                    SELECT COUNT(*)
                    FROM fault_assignments fa
                    WHERE fa.technician_id = t.id
                ) AS total_assignments,

                (
                    SELECT COUNT(DISTINCT fa.fault_id)
                    FROM fault_assignments fa
                    WHERE fa.technician_id = t.id
                ) AS assigned_faults,

                (
                    SELECT COUNT(DISTINCT fa.fault_id)
                    FROM fault_assignments fa
                    JOIN fault_reports f
                        ON f.id = fa.fault_id
                    WHERE fa.technician_id = t.id
                      AND f.status = 'COMPLETED'
                ) AS completed_faults,

                (
                    SELECT COUNT(*)
                    FROM fault_assignments fa
                    WHERE fa.technician_id = t.id
                      AND fa.ended_at IS NULL
                ) AS active_assignments,

                (
                    SELECT COUNT(*)
                    FROM repair_actions ra
                    WHERE ra.technician_id = t.id
                ) AS total_repair_actions

            FROM technicians t

            ORDER BY
                total_repair_actions DESC,
                total_assignments DESC,
                t.full_name ASC
        """).fetchall()

        return {
            "total_technicians": len(reports),
            "technicians": [dict(row) for row in reports]
        }


    finally:
        connection.close()


BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

app.mount(
    "/static",
    StaticFiles(directory=STATIC_DIR),
    name="static"
)

@app.get("/reports/fault-trend")
def get_fault_trend(
    period: Literal["daily", "weekly", "monthly"] = "daily"
):
    connection = get_connection()

    try:
        # تعیین نحوه گروه‌بندی تاریخ‌ها
        date_formats = {
            "daily": "substr(created_at, 1, 10)",
            "weekly": "strftime('%Y-W%W', created_at)",
            "monthly": "strftime('%Y-%m', created_at)"
        }

        date_format = date_formats[period]

        # تعداد خرابی‌های ثبت‌شده در هر بازه
        reports = connection.execute(f"""
            SELECT
                {date_format} AS period,
                COUNT(*) AS total_faults
            FROM fault_reports
            GROUP BY period
            ORDER BY period DESC
            LIMIT ?
        """, (
            30 if period == "daily"
            else 12,
        )).fetchall()

        # مرتب‌سازی از قدیمی به جدید برای نمایش نمودار
        reports = list(reversed(reports))

        return {
            "period_type": period,
            "total_periods": len(reports),
            "data": [
                {
                    "label": row["period"],
                    "count": row["total_faults"]
                }
                for row in reports
            ]
        }

    finally:
        connection.close()


@app.get("/reports/equipment")
def get_equipment_report():
    connection = get_connection()

    try:
        reports = connection.execute("""
            SELECT
                COALESCE(
                    NULLIF(TRIM(equipment_type), ''),
                    'نامشخص'
                ) AS equipment_type,

                COUNT(*) AS total_faults,

                SUM(
                    CASE WHEN priority = 'فوری'
                    THEN 1 ELSE 0 END
                ) AS urgent_faults,

                SUM(
                    CASE WHEN status = 'COMPLETED'
                    THEN 1 ELSE 0 END
                ) AS completed_faults,

                SUM(
                    CASE WHEN is_safety_risk = 1
                    THEN 1 ELSE 0 END
                ) AS safety_risks

            FROM fault_reports

            GROUP BY equipment_type

            ORDER BY total_faults DESC
        """).fetchall()

        return {
            "total_equipment_types": len(reports),
            "data": [
                {
                    "equipment_type": row["equipment_type"],
                    "total_faults": row["total_faults"],
                    "urgent_faults": row["urgent_faults"],
                    "completed_faults": row["completed_faults"],
                    "safety_risks": row["safety_risks"]
                }
                for row in reports
            ]
        }

    finally:
        connection.close()

# =========================================================
# مدیریت برنامه‌های سرویس و نگهداری پیشگیرانه
# =========================================================

@app.post("/maintenance/plans", status_code=201)
def create_maintenance_plan(plan: MaintenancePlanCreate):
    connection = get_connection()

    try:
        # بررسی وجود جایگاه
        station = connection.execute("""
            SELECT station_id
            FROM stations
            WHERE station_id = ?
        """, (plan.station_id,)).fetchone()

        if station is None:
            raise HTTPException(
                status_code=404,
                detail="Station not found"
            )

        # بررسی معتبر بودن تاریخ‌ها
        try:
            next_date = datetime.strptime(
                plan.next_service_date, "%Y-%m-%d"
            ).date()

            last_date = None

            if plan.last_service_date:
                last_date = datetime.strptime(
                    plan.last_service_date, "%Y-%m-%d"
                ).date()

        except ValueError:
            raise HTTPException(
                status_code=400,
                detail="Dates must use YYYY-MM-DD format"
            )

        if last_date and next_date <= last_date:
            raise HTTPException(
                status_code=400,
                detail="Next service date must be after last service date"
            )

        # ثبت برنامه سرویس
        cursor = connection.execute("""
            INSERT INTO maintenance_plans (
                station_id,
                equipment_type,
                interval_days,
                last_service_date,
                next_service_date,
                description
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            plan.station_id,
            plan.equipment_type.strip(),
            plan.interval_days,
            plan.last_service_date,
            plan.next_service_date,
            plan.description
        ))

        connection.commit()

        return {
            "message": "Maintenance plan created successfully",
            "plan_id": cursor.lastrowid,
            "station_id": plan.station_id,
            "equipment_type": plan.equipment_type,
            "next_service_date": plan.next_service_date
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# دریافت فهرست برنامه‌های سرویس
@app.get("/maintenance/plans")
def get_maintenance_plans(
    station_id: str | None = None,
    is_active: bool | None = None
):
    connection = get_connection()

    try:
        query = """
            SELECT
                mp.*,
                s.station_name,

                CASE
                    WHEN mp.is_active = 0 THEN 'غیرفعال'
                    WHEN mp.next_service_date < date('now', 'localtime')
                        THEN 'عقب‌افتاده'
                    WHEN mp.next_service_date = date('now', 'localtime')
                        THEN 'سررسید امروز'
                    WHEN mp.next_service_date <= date('now', '+7 days', 'localtime')
                        THEN 'نزدیک به موعد'
                    ELSE 'برنامه‌ریزی‌شده'
                END AS service_status

            FROM maintenance_plans mp

            JOIN stations s
                ON mp.station_id = s.station_id

            WHERE 1 = 1
        """

        params = []

        if station_id:
            query += " AND mp.station_id = ?"
            params.append(station_id)

        if is_active is not None:
            query += " AND mp.is_active = ?"
            params.append(int(is_active))

        query += """
            ORDER BY
                mp.is_active DESC,
                mp.next_service_date ASC
        """

        plans = connection.execute(
            query, params
        ).fetchall()

        return {
            "total": len(plans),
            "plans": [dict(row) for row in plans]
        }

    finally:
        connection.close()



# دریافت جزئیات یک برنامه سرویس
@app.get("/maintenance/plans/{plan_id}")
def get_maintenance_plan(plan_id: int):
    connection = get_connection()

    try:
        plan = connection.execute("""
            SELECT
                mp.*,
                s.station_name,

                CASE
                    WHEN mp.is_active = 0 THEN 'غیرفعال'
                    WHEN mp.next_service_date < date('now', 'localtime')
                        THEN 'عقب‌افتاده'
                    WHEN mp.next_service_date = date('now', 'localtime')
                        THEN 'سررسید امروز'
                    WHEN mp.next_service_date <= date('now', '+7 days', 'localtime')
                        THEN 'نزدیک به موعد'
                    ELSE 'برنامه‌ریزی‌شده'
                END AS service_status

            FROM maintenance_plans mp

            JOIN stations s
                ON mp.station_id = s.station_id

            WHERE mp.id = ?
        """, (plan_id,)).fetchone()

        if plan is None:
            raise HTTPException(
                status_code=404,
                detail="Maintenance plan not found"
            )

        return dict(plan)

    finally:
        connection.close()



# ویرایش برنامه سرویس
@app.put("/maintenance/plans/{plan_id}")
def update_maintenance_plan(
    plan_id: int,
    plan: MaintenancePlanUpdate
):
    connection = get_connection()

    try:
        existing = connection.execute("""
            SELECT id
            FROM maintenance_plans
            WHERE id = ?
        """, (plan_id,)).fetchone()

        if existing is None:
            raise HTTPException(
                status_code=404,
                detail="Maintenance plan not found"
            )

        try:
            next_date = datetime.strptime(
                plan.next_service_date, "%Y-%m-%d"
            ).date()

            last_date = None

            if plan.last_service_date:
                last_date = datetime.strptime(
                    plan.last_service_date, "%Y-%m-%d"
                ).date()

        except ValueError:
            raise HTTPException(
                status_code=400,
                detail="Dates must use YYYY-MM-DD format"
            )

        if last_date and next_date <= last_date:
            raise HTTPException(
                status_code=400,
                detail="Next service date must be after last service date"
            )

        connection.execute("""
            UPDATE maintenance_plans
            SET
                equipment_type = ?,
                interval_days = ?,
                last_service_date = ?,
                next_service_date = ?,
                description = ?
            WHERE id = ?
        """, (
            plan.equipment_type.strip(),
            plan.interval_days,
            plan.last_service_date,
            plan.next_service_date,
            plan.description,
            plan_id
        ))

        connection.commit()

        return {
            "message": "Maintenance plan updated successfully",
            "plan_id": plan_id
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# غیرفعال‌کردن برنامه سرویس
@app.patch("/maintenance/plans/{plan_id}/deactivate")
def deactivate_maintenance_plan(plan_id: int):
    connection = get_connection()

    try:
        plan = connection.execute("""
            SELECT id, is_active
            FROM maintenance_plans
            WHERE id = ?
        """, (plan_id,)).fetchone()

        if plan is None:
            raise HTTPException(
                status_code=404,
                detail="Maintenance plan not found"
            )

        if plan["is_active"] == 0:
            raise HTTPException(
                status_code=400,
                detail="Maintenance plan is already inactive"
            )

        connection.execute("""
            UPDATE maintenance_plans
            SET is_active = 0
            WHERE id = ?
        """, (plan_id,))

        connection.commit()

        return {
            "message": "Maintenance plan deactivated successfully",
            "plan_id": plan_id
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# =========================================================
# ثبت سوابق سرویس و نگهداری پیشگیرانه
# =========================================================


# =========================================================
# ثبت سوابق سرویس و نگهداری پیشگیرانه
# =========================================================

@app.post("/maintenance/plans/{plan_id}/records", status_code=201)
def create_maintenance_record(
    plan_id: int,
    record: MaintenanceRecordCreate
):
    connection = get_connection()

    try:
        # بررسی وجود برنامه سرویس و دریافت نام جایگاه
        plan = connection.execute("""
            SELECT
                maintenance_plans.*,
                stations.station_name
            FROM maintenance_plans
            LEFT JOIN stations
                ON maintenance_plans.station_id = stations.station_id
            WHERE maintenance_plans.id = ?
        """, (plan_id,)).fetchone()

        if plan is None:
            raise HTTPException(
                status_code=404,
                detail="Maintenance plan not found"
            )

        if plan["is_active"] == 0:
            raise HTTPException(
                status_code=400,
                detail="Inactive maintenance plans cannot receive records"
            )

        # بررسی تاریخ سرویس
        try:
            service_date = datetime.strptime(
                record.service_date, "%Y-%m-%d"
            ).date()

        except ValueError:
            raise HTTPException(
                status_code=400,
                detail="Service date must use YYYY-MM-DD format"
            )

        # بررسی تعمیرکار، در صورت انتخاب
        if record.technician_id is not None:
            technician = connection.execute("""
                SELECT id, is_active
                FROM technicians
                WHERE id = ?
            """, (record.technician_id,)).fetchone()

            if technician is None:
                raise HTTPException(
                    status_code=404,
                    detail="Technician not found"
                )

            if technician["is_active"] == 0:
                raise HTTPException(
                    status_code=400,
                    detail="Inactive technicians cannot perform services"
                )

        # محاسبه تاریخ سرویس بعدی
        next_service_date = (
            service_date + timedelta(days=plan["interval_days"])
        )

        # ثبت سابقه سرویس
        cursor = connection.execute("""
            INSERT INTO maintenance_records (
                plan_id,
                technician_id,
                service_date,
                result,
                notes
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            plan_id,
            record.technician_id,
            record.service_date,
            record.result.strip(),
            record.notes
        ))

        # به‌روزرسانی برنامه سرویس
        connection.execute("""
            UPDATE maintenance_plans
            SET
                last_service_date = ?,
                next_service_date = ?
            WHERE id = ?
        """, (
            record.service_date,
            next_service_date.isoformat(),
            plan_id
        ))

        # ثبت اعلان خودکار
        create_notification(
            connection=connection,
            notification_type="maintenance_record_created",
            title="ثبت سابقه سرویس دوره‌ای",
            message=(
                f"سرویس دوره‌ای تجهیز {plan['equipment_type']} "
                f"در جایگاه {plan['station_name']} "
                f"در تاریخ {record.service_date} ثبت شد. "
                f"تاریخ سرویس بعدی: {next_service_date.isoformat()}."
            ),
            related_type="maintenance_plan",
            related_id=plan_id
        )

        connection.commit()

        return {
            "message": "Maintenance record created successfully",
            "record_id": cursor.lastrowid,
            "plan_id": plan_id,
            "service_date": record.service_date,
            "next_service_date": next_service_date.isoformat()
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# دریافت سوابق سرویس یک برنامه
@app.get("/maintenance/plans/{plan_id}/records")
def get_maintenance_records(plan_id: int):
    connection = get_connection()

    try:
        plan = connection.execute("""
            SELECT id
            FROM maintenance_plans
            WHERE id = ?
        """, (plan_id,)).fetchone()

        if plan is None:
            raise HTTPException(
                status_code=404,
                detail="Maintenance plan not found"
            )

        records = connection.execute("""
            SELECT
                mr.*,
                t.full_name AS technician_name,
                t.specialty AS technician_specialty

            FROM maintenance_records mr

            LEFT JOIN technicians t
                ON mr.technician_id = t.id

            WHERE mr.plan_id = ?

            ORDER BY mr.service_date DESC, mr.id DESC
        """, (plan_id,)).fetchall()

        return {
            "plan_id": plan_id,
            "total": len(records),
            "records": [dict(row) for row in records]
        }

    finally:
        connection.close()

# =========================================================
# آمار و گزارش سرویس‌های دوره‌ای
# =========================================================

@app.get("/maintenance/statistics")
def get_maintenance_statistics():
    connection = get_connection()

    try:
        today = datetime.now().date()
        today_str = today.isoformat()

        next_week = (
            today + timedelta(days=7)
        ).isoformat()

        statistics = connection.execute("""
            SELECT
                COUNT(*) AS total_plans,

                SUM(
                    CASE WHEN is_active = 1
                    THEN 1 ELSE 0 END
                ) AS active_plans,

                SUM(
                    CASE WHEN is_active = 0
                    THEN 1 ELSE 0 END
                ) AS inactive_plans,

                SUM(
                    CASE
                        WHEN is_active = 1
                        AND next_service_date < ?
                        THEN 1 ELSE 0
                    END
                ) AS overdue_services,

                SUM(
                    CASE
                        WHEN is_active = 1
                        AND next_service_date = ?
                        THEN 1 ELSE 0
                    END
                ) AS due_today,

                SUM(
                    CASE
                        WHEN is_active = 1
                        AND next_service_date > ?
                        AND next_service_date <= ?
                        THEN 1 ELSE 0
                    END
                ) AS upcoming_services

            FROM maintenance_plans
        """, (
            today_str,
            today_str,
            today_str,
            next_week
        )).fetchone()

        total_records = connection.execute("""
            SELECT COUNT(*) AS total
            FROM maintenance_records
        """).fetchone()["total"]

        return {
            "total_plans": statistics["total_plans"] or 0,
            "active_plans": statistics["active_plans"] or 0,
            "inactive_plans": statistics["inactive_plans"] or 0,
            "overdue_services": statistics["overdue_services"] or 0,
            "due_today": statistics["due_today"] or 0,
            "upcoming_services": statistics["upcoming_services"] or 0,
            "total_records": total_records
        }

    finally:
        connection.close()

        
# =========================================================
# مرکز اعلان‌ها
# =========================================================

# دریافت فهرست اعلان‌ها و تعداد خوانده‌نشده‌ها
@app.get("/notifications")
def get_notifications(
    unread_only: bool = False,
    limit: int = 100
):
    connection = get_connection()

    try:
        query = """
            SELECT *
            FROM notifications
        """

        if unread_only:
            query += " WHERE is_read = 0"

        query += " ORDER BY created_at DESC, id DESC LIMIT ?"

        notifications = connection.execute(
            query,
            (max(1, min(limit, 500)),)
        ).fetchall()

        unread_count = connection.execute("""
            SELECT COUNT(*)
            FROM notifications
            WHERE is_read = 0
        """).fetchone()[0]

        return {
            "total": len(notifications),
            "unread_count": unread_count,
            "notifications": [
                dict(notification)
                for notification in notifications
            ]
        }

    finally:
        connection.close()


# علامت‌گذاری یک اعلان به‌عنوان خوانده‌شده
@app.patch("/notifications/{notification_id}/read")
def mark_notification_as_read(notification_id: int):
    connection = get_connection()

    try:
        notification = connection.execute("""
            SELECT id
            FROM notifications
            WHERE id = ?
        """, (notification_id,)).fetchone()

        if notification is None:
            raise HTTPException(
                status_code=404,
                detail="Notification not found"
            )

        connection.execute("""
            UPDATE notifications
            SET is_read = 1
            WHERE id = ?
        """, (notification_id,))

        connection.commit()

        return {
            "message": "Notification marked as read",
            "notification_id": notification_id
        }

    finally:
        connection.close()


# علامت‌گذاری تمام اعلان‌ها به‌عنوان خوانده‌شده
@app.patch("/notifications/read-all")
def mark_all_notifications_as_read():
    connection = get_connection()

    try:
        connection.execute("""
            UPDATE notifications
            SET is_read = 1
            WHERE is_read = 0
        """)

        connection.commit()

        return {
            "message": "All notifications marked as read"
        }

    finally:
        connection.close()
