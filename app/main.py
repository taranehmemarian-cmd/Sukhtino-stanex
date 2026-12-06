
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from datetime import datetime
from pathlib import Path
from typing import Literal
from fastapi.responses import FileResponse

from .database import get_connection


app = FastAPI(
    title="SookhtYar API",
    description="Fuel Station Service Management",
    version="1.0.0"
)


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

    finally:
        connection.close()


initialize_database()


# =========================================================
# مدل‌های اطلاعاتی
# =========================================================

class FaultReport(BaseModel):
    station_id: str
    equipment_type: str
    description: str = Field(min_length=5)

    # این فیلد برای سازگاری با فرم قبلی حفظ شده است.
    # اولویت نهایی توسط بک‌اند محاسبه می‌شود.
    priority: Literal["فوری", "متوسط", "عادی"] | None = None

    affected_area: str = ""
    is_safety_risk: bool = False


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

@app.get("/stations")
def get_stations():
    connection = get_connection()

    try:
        cursor = connection.execute("""
            SELECT *
            FROM stations
            ORDER BY station_name
        """)

        stations = [dict(row) for row in cursor.fetchall()]

        return {
            "total": len(stations),
            "stations": stations
        }

    finally:
        connection.close()


@app.post("/stations", status_code=201)
def create_station(station: StationCreate):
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
                source
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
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


@app.get("/stations/{station_id}")
def get_station(station_id: str):
    connection = get_connection()

    try:
        station = connection.execute("""
            SELECT *
            FROM stations
            WHERE station_id = ?
        """, (station_id,)).fetchone()

        if station is None:
            raise HTTPException(
                status_code=404,
                detail="Station not found"
            )

        return dict(station)

    finally:
        connection.close()


@app.put("/stations/{station_id}")
def update_station(
    station_id: str,
    station: StationUpdate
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


@app.delete("/stations/{station_id}")
def delete_station(station_id: str):
    connection = get_connection()

    try:
        station = connection.execute("""
            SELECT id
            FROM stations
            WHERE station_id = ?
        """, (station_id,)).fetchone()

        if station is None:
            raise HTTPException(
                status_code=404,
                detail="Station not found"
            )

        fault = connection.execute("""
            SELECT id
            FROM fault_reports
            WHERE station_id = ?
            LIMIT 1
        """, (station_id,)).fetchone()

        if fault is not None:
            raise HTTPException(
                status_code=400,
                detail="Station cannot be deleted because it has fault reports"
            )

        connection.execute("""
            DELETE FROM stations
            WHERE station_id = ?
        """, (station_id,))

        connection.commit()

        return {
            "message": "Station deleted successfully",
            "station_id": station_id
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
            "SELECT station_id FROM stations WHERE station_id = ?",
            (report.station_id,)
        ).fetchone()

        if station is None:
            raise HTTPException(
                status_code=404,
                detail="Station not found"
            )

        # تعیین خودکار اولویت و دلیل آن
        priority, priority_reason = determine_fault_priority(report)

        created_at = datetime.now().isoformat(timespec="seconds")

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

        connection.commit()

        return {
            "message": "Fault report registered successfully",
            "fault_id": cursor.lastrowid,
            "status": "NEW",
            "priority": priority,
            "priority_reason": priority_reason,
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
                fault_reports.*,
                stations.station_name,
                stations.city_or_district
            FROM fault_reports
            LEFT JOIN stations
                ON fault_reports.station_id = stations.station_id
            ORDER BY fault_reports.id DESC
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
        fault = connection.execute(
            "SELECT id, status FROM fault_reports WHERE id = ?",
            (fault_id,)
        ).fetchone()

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

@app.post("/technicians")
def create_technician(technician: TechnicianCreate):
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


@app.get("/technicians")
def get_technicians():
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


@app.get("/technicians/{technician_id}")
def get_technician(technician_id: int):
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


@app.put("/technicians/{technician_id}")
def update_technician(
    technician_id: int,
    technician: TechnicianUpdate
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


@app.patch("/technicians/{technician_id}/deactivate")
def deactivate_technician(technician_id: int):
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
                detail="Completed fault reports cannot be assigned"
            )

        technician = connection.execute("""
            SELECT id, is_active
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
from fastapi.staticfiles import StaticFiles
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

app.mount(
    "/static",
    StaticFiles(directory=STATIC_DIR),
    name="static"
)