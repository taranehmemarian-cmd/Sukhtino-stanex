
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from datetime import datetime
from pathlib import Path
from typing import Literal
from fastapi.responses import FileResponse

from database import get_connection


app = FastAPI(
    title="SookhtYar API",
    description="Fuel Station Service Management",
    version="1.0.0"
)


# ایجاد و بررسی ساختار دیتابیس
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
                status TEXT NOT NULL DEFAULT 'NEW',
                created_at TEXT NOT NULL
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

        connection.commit()

    finally:
        connection.close()


initialize_database()


# مدل اطلاعات درخواست خرابی
class FaultReport(BaseModel):
    station_id: str
    equipment_type: str
    description: str = Field(min_length=5)
    priority: Literal["فوری", "متوسط", "عادی"] = "عادی"
    affected_area: str = ""
    is_safety_risk: bool = False


# مدل تغییر وضعیت درخواست
class FaultStatusUpdate(BaseModel):
    status: Literal["NEW", "IN_PROGRESS", "COMPLETED"]


# صفحه اصلی سامانه
@app.get("/")
def home():
    html_path = Path(__file__).resolve().parent.parent / "index.html"
    return FileResponse(html_path)


# دریافت فهرست جایگاه‌ها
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


# ثبت درخواست خرابی جدید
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

        created_at = datetime.now().isoformat(timespec="seconds")

        cursor = connection.execute("""
            INSERT INTO fault_reports (
                station_id,
                equipment_type,
                description,
                affected_area,
                is_safety_risk,
                priority,
                status,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            report.station_id,
            report.equipment_type,
            report.description,
            report.affected_area,
            int(report.is_safety_risk),
            report.priority,
            "NEW",
            created_at
        ))

        connection.commit()

        return {
            "message": "Fault report registered successfully",
            "fault_id": cursor.lastrowid,
            "status": "NEW",
            "priority": report.priority,
            "created_at": created_at
        }

    finally:
        connection.close()


# دریافت تمام درخواست‌های خرابی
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


# تغییر وضعیت درخواست خرابی
@app.patch("/faults/{fault_id}/status")
def update_fault_status(
    fault_id: int,
    update: FaultStatusUpdate
):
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

        connection.execute("""
            UPDATE fault_reports
            SET status = ?
            WHERE id = ?
        """, (
            update.status,
            fault_id
        ))

        connection.commit()

        return {
            "message": "Fault status updated successfully",
            "fault_id": fault_id,
            "status": update.status
        }

    finally:
        connection.close()
