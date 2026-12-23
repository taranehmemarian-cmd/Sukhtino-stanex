import sqlite3

from fastapi import FastAPI, HTTPException, Header, Request
from pydantic import BaseModel, Field
from datetime import datetime, timedelta
import calendar
from pathlib import Path
from fastapi.responses import FileResponse, RedirectResponse, JSONResponse
from typing import Literal
from .database import get_connection
from zoneinfo import ZoneInfo
from fastapi.staticfiles import StaticFiles
import jwt
import re
import os, json, secrets, hashlib
import urllib.request
import urllib.error

from fastapi import Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from .security import (
    verify_password,
    create_access_token,
    decode_access_token,
    hash_password
)

app = FastAPI(
    title="SookhtYar API",
    description="Fuel Station Service Management",
    version="1.1.0"
)


@app.get("/health")
def health_check():
    """Lightweight liveness/readiness check including SQLite connectivity."""
    connection = get_connection()
    try:
        connection.execute("SELECT 1").fetchone()
        return {"status": "ok", "database": "connected"}
    except Exception:
        raise HTTPException(status_code=503, detail="Database is unavailable")
    finally:
        connection.close()

IRAN_TZ = ZoneInfo("Asia/Tehran")

def iran_now():
    return datetime.now(IRAN_TZ).isoformat(timespec="seconds")

# =========================================================
# تابع مشترک ثبت اعلان
# =========================================================



def get_notification_recipients(
    connection,
    related_type: str = None,
    related_id: int = None,
    notification_type: str = None
) -> list[int]:
    """
    تعیین گیرندگان اعلان بر اساس موضوع اعلان و ارتباط آن با جایگاه/خرابی.

    قواعد:
    - مدیران شرکت خدماتی اعلان‌های عملیاتی را دریافت می‌کنند.
    - مدیر و اپراتور هر جایگاه فقط اعلان‌های جایگاه متصل به حسابشان را می‌گیرند.
    - تعمیرکار فقط اعلان خرابی‌هایی را می‌گیرد که به او تخصیص داده شده‌اند.
    """

    recipient_ids = set()

    station_id = None
    fault_id = None
    service_company_id = None

    if related_type == "fault" and related_id is not None:
        fault_id = related_id
        fault = connection.execute("""
            SELECT station_id, service_company_id
            FROM fault_reports
            WHERE id = ?
        """, (related_id,)).fetchone()

        if fault:
            station_id = fault["station_id"]
            service_company_id = fault["service_company_id"]

    elif related_type == "maintenance_plan" and related_id is not None:
        plan = connection.execute("""
            SELECT mp.station_id, c.service_company_id
            FROM maintenance_plans mp
            LEFT JOIN station_service_contracts c
              ON c.station_id = mp.station_id AND c.status = 'ACTIVE'
            WHERE mp.id = ?
        """, (related_id,)).fetchone()

        if plan:
            station_id = plan["station_id"]
            service_company_id = plan["service_company_id"]

    # مدیران کل سامانه نیز اعلان‌های عملیاتی را دریافت می‌کنند.
    platform_admins = connection.execute("""
        SELECT id FROM users
        WHERE is_platform_admin = 1 AND is_active = 1
    """).fetchall()
    recipient_ids.update(row["id"] for row in platform_admins)

    # مدیران شرکت مربوط به همان جایگاه/خرابی
    if service_company_id is not None:
        managers = connection.execute("""
            SELECT id FROM users
            WHERE role = 'service_manager'
              AND is_active = 1
              AND service_company_id = ?
        """, (service_company_id,)).fetchall()
        recipient_ids.update(row["id"] for row in managers)

    # مدیران و اپراتورهای متصل به جایگاه مربوط
    if station_id:
        if notification_type in ("mission_accepted", "awaiting_station_confirmation", "technician_assigned", "technician_unable"):
            station_role_filter = "u.role = 'station_manager'"
        else:
            station_role_filter = "u.role IN ('station_manager', 'station_operator')"
        station_users = connection.execute(f"""
            SELECT u.id
            FROM users u
            JOIN user_stations us ON us.user_id = u.id
            WHERE us.station_id = ?
              AND u.is_active = 1
              AND {station_role_filter}
        """, (station_id,)).fetchall()
        recipient_ids.update(row["id"] for row in station_users)

    # در زمان انتشار مأموریت، تعمیرکاران فعال دارای تخصص مرتبط مطلع شوند.
    if fault_id is not None and notification_type == "fault_approved":
        fault_info = connection.execute(
            "SELECT equipment_type, service_company_id FROM fault_reports WHERE id = ?", (fault_id,)
        ).fetchone()
        if fault_info:
            tech_users = connection.execute("""
                SELECT u.id, t.specialty
                FROM users u
                JOIN technicians t ON t.id = u.technician_id
                WHERE u.role = 'technician' AND u.is_active = 1 AND t.is_active = 1
                  AND t.service_company_id = ?
            """, (fault_info["service_company_id"],)).fetchall()
            for tech_user in tech_users:
                recipient_ids.add(tech_user["id"])

    # تعمیرکاران مرتبط با خرابی
    if fault_id is not None:
        technicians = connection.execute("""
            SELECT DISTINCT u.id
            FROM users u
            JOIN fault_assignments fa
              ON fa.technician_id = u.technician_id
            WHERE fa.fault_id = ?
              AND fa.ended_at IS NULL
              AND u.role = 'technician'
              AND u.is_active = 1
        """, (fault_id,)).fetchall()
        recipient_ids.update(row["id"] for row in technicians)

        # تعمیرکار قبلی نیز باید از رد نتیجه تعمیر مطلع شود، حتی اگر تخصیصش بسته شده باشد.
        if notification_type == "repair_result_rejected":
            previous_technician = connection.execute("""
                SELECT u.id
                FROM fault_assignments fa
                JOIN users u ON u.technician_id = fa.technician_id
                WHERE fa.fault_id = ? AND u.role = 'technician' AND u.is_active = 1
                ORDER BY fa.id DESC LIMIT 1
            """, (fault_id,)).fetchone()
            if previous_technician:
                recipient_ids.add(previous_technician["id"])

    return sorted(recipient_ids)


def create_notification(
    connection,
    notification_type: str,
    title: str,
    message: str,
    related_type: str = None,
    related_id: int = None,
    recipient_user_ids: list[int] | None = None,
    event_key: str | None = None
):
    cursor = connection.execute("""
        INSERT OR IGNORE INTO notifications (
            notification_type,
            title,
            message,
            related_type,
            related_id,
            created_at,
            event_key
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        notification_type,
        title,
        message,
        related_type,
        related_id,
        iran_now(),
        event_key
    ))

    if event_key:
        event_row = connection.execute("SELECT id FROM notifications WHERE event_key = ?", (event_key,)).fetchone()
        if event_row is None:
            raise RuntimeError("Notification event key could not be persisted")
        notification_id = event_row["id"]
        if cursor.rowcount == 0:
            return notification_id
    else:
        notification_id = cursor.lastrowid

    # اگر گیرنده به‌صورت صریح تعیین نشده باشد، بر اساس جایگاه/خرابی
    # و نقش کاربران به‌صورت خودکار تعیین می‌شود.
    if recipient_user_ids is None:
        recipient_user_ids = get_notification_recipients(
            connection=connection,
            related_type=related_type,
            related_id=related_id,
            notification_type=notification_type
        )

    unique_user_ids = set(recipient_user_ids or [])

    for user_id in unique_user_ids:
        connection.execute("""
            INSERT OR IGNORE INTO notification_recipients (
                notification_id,
                user_id
            )
            SELECT ?, id
            FROM users
            WHERE id = ?
              AND is_active = 1
        """, (
            notification_id,
            user_id
        ))

    return notification_id


    
def _idempotency_replay(connection, user_id: int, endpoint: str, key: str, payload: dict):
    """Return a stored response for an identical retry, or raise on key reuse."""
    request_hash = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    row = connection.execute(
        "SELECT request_hash, response_json, status_code FROM api_idempotency WHERE user_id=? AND endpoint=? AND idempotency_key=?",
        (user_id, endpoint, key)
    ).fetchone()
    if row is None:
        return request_hash, None
    if row["request_hash"] != request_hash:
        raise HTTPException(status_code=409, detail="Idempotency-Key قبلاً برای درخواست دیگری استفاده شده است.")
    return request_hash, (json.loads(row["response_json"]), int(row["status_code"]))


def _idempotency_save(connection, user_id: int, endpoint: str, key: str, request_hash: str, response: dict, status_code: int = 200):
    connection.execute(
        "INSERT INTO api_idempotency(user_id, endpoint, idempotency_key, request_hash, response_json, status_code) VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, endpoint, key, request_hash, json.dumps(response, ensure_ascii=False), status_code)
    )


# =========================================================
# ایجاد و بررسی ساختار دیتابیس
# =========================================================



def generate_maintenance_due_notifications(connection):
    """ثبت یک اعلان برای هر برنامه در روز سررسید یا پس از آن؛ بدون اعلان تکراری."""
    today = datetime.now(IRAN_TZ).date().isoformat()
    due_plans = connection.execute("""
        SELECT id, station_id, equipment_type, next_service_date
        FROM maintenance_plans
        WHERE is_active = 1 AND next_service_date <= ?
    """, (today,)).fetchall()
    for plan in due_plans:
        exists = connection.execute("""
            SELECT 1 FROM maintenance_due_alerts
            WHERE plan_id = ? AND due_date = ?
        """, (plan["id"], plan["next_service_date"])).fetchone()
        if exists:
            continue
        late = plan["next_service_date"] < today
        create_notification(
            connection,
            "maintenance_overdue" if late else "maintenance_due",
            "سرویس دوره‌ای از موعد گذشته است" if late else "موعد سرویس دوره‌ای فرا رسیده است",
            f"سرویس تجهیز {plan['equipment_type']} در جایگاه {plan['station_id']} "
            f"برای تاریخ {plan['next_service_date']} برنامه‌ریزی شده است. لطفاً وضعیت آن را بررسی کنید.",
            "maintenance_plan",
            plan["id"],
            event_key=f"maintenance_due:{plan['id']}:{plan['next_service_date']}"
        )
        connection.execute("""
            INSERT OR IGNORE INTO maintenance_due_alerts(plan_id, due_date)
            VALUES (?, ?)
        """, (plan["id"], plan["next_service_date"]))


def initialize_database():
    connection = get_connection()
    connection.execute("PRAGMA foreign_keys = OFF")

    try:
        # جدول جایگاه‌ها باید پیش از ایجاد قراردادها و سایر جداول وابسته وجود داشته باشد.
        # این جدول در نسخه‌های قبلی فقط از طریق import_stations.py ساخته می‌شد
        # و اجرای مستقیم برنامه روی دیتابیس تازه باعث خطای no such table: stations می‌شد.
        connection.execute("""
            CREATE TABLE IF NOT EXISTS stations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                station_id TEXT UNIQUE,
                station_name TEXT NOT NULL,
                city_or_district TEXT,
                county TEXT,
                address_or_location_code TEXT,
                fuel_types TEXT,
                phone TEXT,
                verification_status TEXT,
                source TEXT,
                is_active INTEGER NOT NULL DEFAULT 1
            )
        """)
        station_columns = {r["name"] for r in connection.execute("PRAGMA table_info(stations)").fetchall()}
        if "is_active" not in station_columns:
            connection.execute("ALTER TABLE stations ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1")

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
                is_emergency INTEGER NOT NULL DEFAULT 0,
                workflow_status TEXT NOT NULL DEFAULT 'PENDING_APPROVAL',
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

        # ساختار چندشرکتی سوختینو
        connection.execute("""
            CREATE TABLE IF NOT EXISTS service_companies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_name TEXT NOT NULL,
                national_id TEXT,
                phone TEXT,
                email TEXT,
                address TEXT,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS station_service_contracts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                station_id TEXT NOT NULL,
                service_company_id INTEGER NOT NULL,
                start_date TEXT NOT NULL,
                end_date TEXT,
                status TEXT NOT NULL DEFAULT 'ACTIVE'
                    CHECK(status IN ('ACTIVE','ENDED','CANCELLED')),
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (station_id) REFERENCES stations(station_id)
                    ON UPDATE CASCADE ON DELETE RESTRICT,
                FOREIGN KEY (service_company_id) REFERENCES service_companies(id)
                    ON DELETE RESTRICT
            )
        """)

        connection.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_one_active_station_contract
            ON station_service_contracts(station_id)
            WHERE status = 'ACTIVE'
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_contract_company_status
            ON station_service_contracts(service_company_id, status)
        """)
        # ستون‌های مالکیت سازمانی؛ مهاجرت‌ها بدون حذف اطلاعات قبلی
        tech_columns = {r["name"] for r in connection.execute("PRAGMA table_info(technicians)").fetchall()}
        if "service_company_id" not in tech_columns:
            connection.execute("ALTER TABLE technicians ADD COLUMN service_company_id INTEGER REFERENCES service_companies(id)")

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_technicians_company
            ON technicians(service_company_id)
        """)

        # جدول کاربران و سطح دسترسی
               # جدول کاربران با چهار نقش جدید
        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                full_name TEXT NOT NULL,
                role TEXT NOT NULL CHECK (
                    role IN (
                        'service_manager',
                        'station_manager',
                        'station_operator',
                        'technician'
                    )
                ),
                technician_id INTEGER UNIQUE,
                is_active INTEGER NOT NULL DEFAULT 1,
                token_version INTEGER NOT NULL DEFAULT 0,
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

        # مهاجرت جدول قدیمی کاربران به نقش‌های جدید
        users_table = connection.execute("""
            SELECT sql
            FROM sqlite_master
            WHERE type = 'table' AND name = 'users'
        """).fetchone()

        users_sql = users_table["sql"] if users_table else ""

        if "'service_manager'" not in users_sql:
            connection.execute("""
                CREATE TABLE users_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    full_name TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (
                        role IN (
                            'service_manager',
                            'station_manager',
                            'station_operator',
                            'technician'
                        )
                    ),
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
                INSERT INTO users_new (
                    id,
                    username,
                    password_hash,
                    full_name,
                    role,
                    technician_id,
                    is_active,
                    created_at
                )
                SELECT
                    id,
                    username,
                    password_hash,
                    full_name,
                    CASE role
                        WHEN 'manager' THEN 'service_manager'
                        WHEN 'operator' THEN 'station_operator'
                        ELSE role
                    END,
                    technician_id,
                    is_active,
                    created_at
                FROM users
            """)

            connection.execute("DROP TABLE users")
            connection.execute("ALTER TABLE users_new RENAME TO users")

        # نسخه توکن برای باطل‌کردن نشست‌های قبلی پس از تغییر/بازنشانی رمز
        user_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(users)").fetchall()
        }
        if "token_version" not in user_columns:
            connection.execute("""
                ALTER TABLE users
                ADD COLUMN token_version INTEGER NOT NULL DEFAULT 0
            """)

        user_columns = {r["name"] for r in connection.execute("PRAGMA table_info(users)").fetchall()}
        if "service_company_id" not in user_columns:
            connection.execute("ALTER TABLE users ADD COLUMN service_company_id INTEGER REFERENCES service_companies(id)")
        if "is_platform_admin" not in user_columns:
            connection.execute("ALTER TABLE users ADD COLUMN is_platform_admin INTEGER NOT NULL DEFAULT 0")
        user_columns = {r["name"] for r in connection.execute("PRAGMA table_info(users)").fetchall()}
        if "phone" not in user_columns:
            connection.execute("ALTER TABLE users ADD COLUMN phone TEXT")
        user_columns = {r["name"] for r in connection.execute("PRAGMA table_info(users)").fetchall()}
        if "registration_company_name" not in user_columns:
            connection.execute("ALTER TABLE users ADD COLUMN registration_company_name TEXT")
        if "registration_station_name" not in user_columns:
            connection.execute("ALTER TABLE users ADD COLUMN registration_station_name TEXT")

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_users_company
            ON users(service_company_id)
        """)

        # ارتباط کاربران با جایگاه‌ها
        connection.execute("""
            CREATE TABLE IF NOT EXISTS user_stations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                station_id TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (user_id, station_id),
                FOREIGN KEY (user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE,
                FOREIGN KEY (station_id)
                    REFERENCES stations(station_id)
                    ON UPDATE CASCADE
                    ON DELETE RESTRICT
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_user_stations_station_id
            ON user_stations(station_id)
        """)

        # جلوگیری از اتصال مدیر شرکت یا تعمیرکار به جایگاه
        connection.execute("""
            CREATE TRIGGER IF NOT EXISTS validate_user_station_insert
            BEFORE INSERT ON user_stations
            BEGIN
                SELECT CASE
                    WHEN (
                        SELECT role FROM users WHERE id = NEW.user_id
                    ) NOT IN ('station_manager', 'station_operator')
                    THEN RAISE(
                        ABORT,
                        'این نقش مجاز به اتصال به جایگاه نیست'
                    )
                END;

                SELECT CASE
                    WHEN (
                        SELECT role FROM users WHERE id = NEW.user_id
                    ) = 'station_operator'
                    AND EXISTS (
                        SELECT 1
                        FROM user_stations
                        WHERE user_id = NEW.user_id
                    )
                    THEN RAISE(
                        ABORT,
                        'اپراتور فقط می‌تواند به یک جایگاه متصل باشد'
                    )
                END;
            END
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
            UPDATE fault_assignments
            SET ended_at = CURRENT_TIMESTAMP
            WHERE ended_at IS NULL
              AND id NOT IN (
                  SELECT MAX(id) FROM fault_assignments
                  WHERE ended_at IS NULL GROUP BY fault_id
              )
        """)

        connection.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_one_active_assignment_per_fault
            ON fault_assignments(fault_id) WHERE ended_at IS NULL
        """)

        # Enforce the one-active-mission-per-technician invariant at the database layer too.
        # Do not silently close or delete operational assignments during migration.
        duplicate_active_technicians = connection.execute("""
            SELECT technician_id, GROUP_CONCAT(fault_id) AS fault_ids
            FROM fault_assignments
            WHERE ended_at IS NULL
            GROUP BY technician_id
            HAVING COUNT(*) > 1
        """).fetchall()
        if duplicate_active_technicians:
            conflicts = "; ".join(
                f"technician_id={row['technician_id']}: faults={row['fault_ids']}"
                for row in duplicate_active_technicians
            )
            raise RuntimeError(
                "تخصیص‌های فعال تکراری برای تعمیرکار پیدا شد؛ "
                "برای جلوگیری از تغییر خودکار سوابق، ابتدا تعارض‌ها را دستی تعیین تکلیف کنید: "
                + conflicts
            )
        connection.execute("""
            DROP INDEX IF EXISTS idx_one_active_assignment_per_technician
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

        # A18: event key makes notification creation idempotent across retries.
        notification_columns = {r["name"] for r in connection.execute("PRAGMA table_info(notifications)").fetchall()}
        if "event_key" not in notification_columns:
            connection.execute("ALTER TABLE notifications ADD COLUMN event_key TEXT")
        connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_notifications_event_key ON notifications(event_key) WHERE event_key IS NOT NULL")

        # A18: persist successful API responses for safe client retries.
        connection.execute("""
            CREATE TABLE IF NOT EXISTS api_idempotency (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                endpoint TEXT NOT NULL,
                idempotency_key TEXT NOT NULL,
                request_hash TEXT NOT NULL,
                response_json TEXT NOT NULL,
                status_code INTEGER NOT NULL DEFAULT 200,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, endpoint, idempotency_key)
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

        
        # بررسی ستون‌های جدول خرابی و اجرای مهاجرت‌ها به‌صورت idempotent
        # بعد از هر ALTER، مجموعه ستون‌ها به‌روز می‌شود تا هیچ ستونی
        # در ادامه همین اجرا دوباره اضافه نشود.
        columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(fault_reports)"
            ).fetchall()
        }

        if "priority" not in columns:
            connection.execute("""
                ALTER TABLE fault_reports
                ADD COLUMN priority TEXT NOT NULL DEFAULT 'عادی'
            """)
            columns.add("priority")

        if "priority_reason" not in columns:
            connection.execute("""
                ALTER TABLE fault_reports
                ADD COLUMN priority_reason TEXT
            """)
            columns.add("priority_reason")

        if "is_emergency" not in columns:
            connection.execute("""
                ALTER TABLE fault_reports
                ADD COLUMN is_emergency INTEGER NOT NULL DEFAULT 0
            """)
            columns.add("is_emergency")

        # فقط در صورت اضافه شدن جدید ستون، وضعیت‌های قدیمی مهاجرت کنند.
        workflow_status_added = "workflow_status" not in columns

        if workflow_status_added:
            connection.execute("""
                ALTER TABLE fault_reports
                ADD COLUMN workflow_status TEXT NOT NULL
                DEFAULT 'PENDING_APPROVAL'
            """)
            columns.add("workflow_status")

            connection.execute("""
                UPDATE fault_reports
                SET workflow_status = CASE
                    WHEN status = 'COMPLETED' THEN 'COMPLETED'
                    WHEN status = 'IN_PROGRESS' THEN 'IN_PROGRESS'
                    ELSE 'PENDING_APPROVAL'
                END
            """)

        fault_columns = {r["name"] for r in connection.execute("PRAGMA table_info(fault_reports)").fetchall()}
        if "service_company_id" not in fault_columns:
            connection.execute("ALTER TABLE fault_reports ADD COLUMN service_company_id INTEGER REFERENCES service_companies(id)")

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_faults_company
            ON fault_reports(service_company_id)
        """)

        # تاریخچه گردش کار خرابی‌ها
        connection.execute("""
            CREATE TABLE IF NOT EXISTS fault_workflow_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fault_id INTEGER NOT NULL,
                actor_user_id INTEGER,
                event_type TEXT NOT NULL,
                old_workflow_status TEXT,
                new_workflow_status TEXT,
                reason TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (fault_id)
                    REFERENCES fault_reports(id)
                    ON DELETE CASCADE,
                FOREIGN KEY (actor_user_id)
                    REFERENCES users(id)
                    ON DELETE SET NULL
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_fault_workflow_history_fault
            ON fault_workflow_history(fault_id)
        """)

        # ثبت سابقه اولیه برای خرابی‌های قدیمی، بدون تکرار
        connection.execute("""
            INSERT INTO fault_workflow_history (
                fault_id,
                actor_user_id,
                event_type,
                old_workflow_status,
                new_workflow_status,
                reason,
                created_at
            )
            SELECT
                f.id,
                NULL,
                'LEGACY_IMPORTED',
                NULL,
                f.workflow_status,
                'ثبت خودکار اطلاعات خرابی‌های قبلی',
                f.created_at
            FROM fault_reports f
            WHERE NOT EXISTS (
                SELECT 1
                FROM fault_workflow_history h
                WHERE h.fault_id = f.id
                  AND h.event_type = 'LEGACY_IMPORTED'
            )
        """)

        # ارتباط اعلان‌ها با کاربران
        connection.execute("""
            CREATE TABLE IF NOT EXISTS notification_recipients (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                notification_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                is_read INTEGER NOT NULL DEFAULT 0,
                read_at TEXT,
                UNIQUE (notification_id, user_id),
                FOREIGN KEY (notification_id)
                    REFERENCES notifications(id)
                    ON DELETE CASCADE,
                FOREIGN KEY (user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_notification_recipients_user_read
            ON notification_recipients(user_id, is_read)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_notification_recipients_notification
            ON notification_recipients(notification_id, user_id)
        """)


        # ساختار اشتراک مستقل برای شرکت خدماتی و جایگاه
        connection.execute("""
            CREATE TABLE IF NOT EXISTS subscription_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                account_type TEXT NOT NULL CHECK(account_type IN ('service_company','station')),
                billing_cycle TEXT NOT NULL CHECK(billing_cycle IN ('monthly','yearly')),
                duration_days INTEGER NOT NULL CHECK(duration_days > 0),
                price_amount INTEGER NOT NULL DEFAULT 0 CHECK(price_amount >= 0),
                currency TEXT NOT NULL DEFAULT 'IRR',
                description TEXT,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        plan_columns = {r["name"] for r in connection.execute("PRAGMA table_info(subscription_plans)").fetchall()}
        if "tier_code" not in plan_columns:
            connection.execute("ALTER TABLE subscription_plans ADD COLUMN tier_code TEXT NOT NULL DEFAULT 'free'")
        if "station_limit" not in plan_columns:
            connection.execute("ALTER TABLE subscription_plans ADD COLUMN station_limit INTEGER NOT NULL DEFAULT 1")

        connection.execute("""
            CREATE TABLE IF NOT EXISTS subscriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_type TEXT NOT NULL CHECK(account_type IN ('service_company','station')),
                account_id TEXT NOT NULL,
                plan_id INTEGER NOT NULL,
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'ACTIVE'
                    CHECK(status IN ('PENDING','ACTIVE','EXPIRED','CANCELLED')),
                notes TEXT,
                created_by INTEGER,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(plan_id) REFERENCES subscription_plans(id),
                FOREIGN KEY(created_by) REFERENCES users(id) ON DELETE SET NULL
            )
        """)
        connection.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_one_live_subscription_per_account
            ON subscriptions(account_type, account_id)
            WHERE status IN ('PENDING','ACTIVE')
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS invoices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subscription_id INTEGER NOT NULL,
                invoice_number TEXT NOT NULL UNIQUE,
                amount INTEGER NOT NULL CHECK(amount >= 0),
                currency TEXT NOT NULL DEFAULT 'IRR',
                status TEXT NOT NULL DEFAULT 'UNPAID'
                    CHECK(status IN ('UNPAID','PAID','VOID')),
                issue_date TEXT NOT NULL,
                due_date TEXT NOT NULL,
                coverage_start_date TEXT,
                coverage_end_date TEXT,
                paid_at TEXT,
                payment_method TEXT,
                payment_reference TEXT,
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(subscription_id) REFERENCES subscriptions(id) ON DELETE RESTRICT
            )
        """)
        invoice_columns = {r["name"] for r in connection.execute("PRAGMA table_info(invoices)").fetchall()}
        if "coverage_start_date" not in invoice_columns:
            connection.execute("ALTER TABLE invoices ADD COLUMN coverage_start_date TEXT")
        if "coverage_end_date" not in invoice_columns:
            connection.execute("ALTER TABLE invoices ADD COLUMN coverage_end_date TEXT")

        connection.execute("""
            CREATE TABLE IF NOT EXISTS subscription_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subscription_id INTEGER NOT NULL,
                actor_user_id INTEGER,
                event_type TEXT NOT NULL,
                details TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(subscription_id) REFERENCES subscriptions(id) ON DELETE CASCADE,
                FOREIGN KEY(actor_user_id) REFERENCES users(id) ON DELETE SET NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS subscription_activation_codes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code_hash TEXT NOT NULL UNIQUE,
                code_prefix TEXT NOT NULL,
                account_type TEXT NOT NULL CHECK(account_type IN ('service_company','station')),
                account_id TEXT NOT NULL,
                plan_id INTEGER NOT NULL,
                expires_at TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                redeemed_at TEXT,
                redeemed_by INTEGER,
                subscription_id INTEGER,
                created_by INTEGER,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(plan_id) REFERENCES subscription_plans(id),
                FOREIGN KEY(redeemed_by) REFERENCES users(id) ON DELETE SET NULL,
                FOREIGN KEY(subscription_id) REFERENCES subscriptions(id) ON DELETE SET NULL,
                FOREIGN KEY(created_by) REFERENCES users(id) ON DELETE SET NULL
            )
        """)
        connection.execute("CREATE INDEX IF NOT EXISTS idx_subscription_codes_account ON subscription_activation_codes(account_type, account_id, is_active)")

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_subscriptions_account
            ON subscriptions(account_type, account_id, status)
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_invoices_status_due
            ON invoices(status, due_date)
        """)

        # تراکنش‌های درگاه؛ authority یکتا است تا callback تکراری نتواند اشتراک را دوباره فعال کند.
        connection.execute("""
            CREATE TABLE IF NOT EXISTS payment_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                invoice_id INTEGER NOT NULL,
                provider TEXT NOT NULL DEFAULT 'zarinpal',
                authority TEXT NOT NULL UNIQUE,
                amount INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'PENDING'
                    CHECK(status IN ('PENDING','PAID','FAILED')),
                ref_id TEXT,
                raw_response TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                verified_at TEXT,
                FOREIGN KEY(invoice_id) REFERENCES invoices(id) ON DELETE RESTRICT
            )
        """)
        if "cancelled_at" not in {r[1] for r in connection.execute("PRAGMA table_info(payment_attempts)")}:
            connection.execute("ALTER TABLE payment_attempts ADD COLUMN cancelled_at TEXT")

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_payment_attempts_invoice
            ON payment_attempts(invoice_id, status)
        """)
        # جلوگیری از تکرار اعلان سررسید یک برنامه در یک تاریخ
        connection.execute("""
            CREATE TABLE IF NOT EXISTS maintenance_due_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plan_id INTEGER NOT NULL,
                due_date TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(plan_id, due_date),
                FOREIGN KEY(plan_id) REFERENCES maintenance_plans(id) ON DELETE CASCADE
            )
        """)

        # انتقال اعلان‌های قدیمی به مدیر شرکت خدماتی
        connection.execute("""
            INSERT OR IGNORE INTO notification_recipients (
                notification_id,
                user_id,
                is_read
            )
            SELECT
                n.id,
                u.id,
                n.is_read
            FROM notifications n
            CROSS JOIN users u
            WHERE u.role = 'service_manager'
              AND u.is_active = 1
        """)

        # تکمیل گیرندگان اعلان‌های قدیمی مرتبط با خرابی‌ها برای کاربران همان جایگاه
        connection.execute("""
            INSERT OR IGNORE INTO notification_recipients (
                notification_id, user_id, is_read
            )
            SELECT DISTINCT n.id, u.id, n.is_read
            FROM notifications n
            JOIN fault_reports fr
              ON n.related_type = 'fault'
             AND n.related_id = fr.id
            JOIN user_stations us
              ON us.station_id = fr.station_id
            JOIN users u
              ON u.id = us.user_id
            WHERE u.is_active = 1
              AND u.role IN ('station_manager', 'station_operator')
        """)

        # تکمیل گیرندگان اعلان‌های قدیمی برای تعمیرکاران مرتبط با خرابی
        connection.execute("""
            INSERT OR IGNORE INTO notification_recipients (
                notification_id, user_id, is_read
            )
            SELECT DISTINCT n.id, u.id, n.is_read
            FROM notifications n
            JOIN fault_assignments fa
              ON n.related_type = 'fault'
             AND n.related_id = fa.fault_id
            JOIN users u
              ON u.technician_id = fa.technician_id
            WHERE u.role = 'technician'
              AND u.is_active = 1
        """)

        # تکمیل گیرندگان اعلان‌های قدیمی مربوط به سرویس‌های دوره‌ای
        connection.execute("""
            INSERT OR IGNORE INTO notification_recipients (
                notification_id, user_id, is_read
            )
            SELECT DISTINCT n.id, u.id, n.is_read
            FROM notifications n
            JOIN maintenance_plans mp
              ON n.related_type = 'maintenance_plan'
             AND n.related_id = mp.id
            JOIN user_stations us
              ON us.station_id = mp.station_id
            JOIN users u
              ON u.id = us.user_id
            WHERE u.is_active = 1
              AND u.role IN ('station_manager', 'station_operator')
        """)


        # ایجاد شرکت پیش‌فرض و انتقال بدون حذف اطلاعات نسخه تک‌شرکتی
        default_company = connection.execute(
            "SELECT id FROM service_companies ORDER BY id LIMIT 1"
        ).fetchone()
        if default_company is None:
            default_company_id = connection.execute("""
                INSERT INTO service_companies (company_name, phone, address)
                VALUES ('شرکت خدماتی سوختینو', NULL, NULL)
            """).lastrowid
        else:
            default_company_id = default_company["id"]

        # مدیر خدمات فعلی به‌عنوان مدیر کل سامانه حفظ می‌شود تا دسترسی فعلی از بین نرود.
        legacy_manager = connection.execute("""
            SELECT id FROM users WHERE role = 'service_manager'
            ORDER BY id LIMIT 1
        """).fetchone()
        if legacy_manager:
            connection.execute("""
                UPDATE users
                SET service_company_id = COALESCE(service_company_id, ?),
                    is_platform_admin = 1
                WHERE id = ?
            """, (default_company_id, legacy_manager["id"]))

        connection.execute("""
            UPDATE users
            SET service_company_id = ?
            WHERE role = 'service_manager'
              AND service_company_id IS NULL
        """, (default_company_id,))
        connection.execute("""
            UPDATE technicians
            SET service_company_id = ?
            WHERE service_company_id IS NULL
        """, (default_company_id,))
        connection.execute("""
            UPDATE users
            SET service_company_id = (
                SELECT t.service_company_id FROM technicians t
                WHERE t.id = users.technician_id
            )
            WHERE role = 'technician' AND service_company_id IS NULL
        """)

        # جایگاه‌های فعلی به شرکت اولیه منتسب می‌شوند؛ تاریخچه خرابی‌ها نیز مالکیت می‌گیرد.
        connection.execute("""
            INSERT INTO station_service_contracts (
                station_id, service_company_id, start_date, status, notes
            )
            SELECT s.station_id, ?, date('now'), 'ACTIVE',
                   'قرارداد اولیه ایجادشده هنگام مهاجرت به ساختار چندشرکتی'
            FROM stations s
            WHERE NOT EXISTS (
                SELECT 1 FROM station_service_contracts c
                WHERE c.station_id = s.station_id AND c.status = 'ACTIVE'
            )
        """, (default_company_id,))
        connection.execute("""
            UPDATE fault_reports
            SET service_company_id = ?
            WHERE service_company_id IS NULL
        """, (default_company_id,))

        # درخواست‌های عمومی عضویت؛ اطلاعات رمز فقط به‌صورت hash نگهداری می‌شود.
        connection.execute("""
            CREATE TABLE IF NOT EXISTS membership_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_type TEXT NOT NULL CHECK(request_type IN ('service_company','station')),
                organization_name TEXT NOT NULL,
                full_name TEXT NOT NULL,
                username TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                phone TEXT NOT NULL,
                station_id TEXT,
                national_id TEXT,
                status TEXT NOT NULL DEFAULT 'PENDING' CHECK(status IN ('PENDING','APPROVED','REJECTED')),
                review_note TEXT,
                reviewed_by INTEGER,
                reviewed_at TEXT,
                created_at TEXT NOT NULL,
                created_user_id INTEGER,
                created_account_id TEXT,
                FOREIGN KEY(reviewed_by) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_membership_requests_status_created
            ON membership_requests(status, created_at DESC)
        """)
        connection.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_membership_pending_username
            ON membership_requests(username COLLATE NOCASE) WHERE status = 'PENDING'
        """)

        # دارایی‌ها، سکوها و قطعات هر جایگاه (مهاجرت افزایشی و بدون حذف داده)
        connection.execute("""CREATE TABLE IF NOT EXISTS station_assets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            station_id TEXT NOT NULL,
            asset_type TEXT NOT NULL CHECK(asset_type IN ('platform','equipment','part','facility')),
            name TEXT NOT NULL, code TEXT, quantity INTEGER NOT NULL DEFAULT 1,
            status TEXT NOT NULL DEFAULT 'ACTIVE', notes TEXT,
            created_by INTEGER, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(station_id) REFERENCES stations(station_id) ON UPDATE CASCADE,
            FOREIGN KEY(created_by) REFERENCES users(id)
        )""")
        tech_cols_now = {r['name'] for r in connection.execute('PRAGMA table_info(technicians)').fetchall()}
        if 'specialties_json' not in tech_cols_now:
            connection.execute("ALTER TABLE technicians ADD COLUMN specialties_json TEXT NOT NULL DEFAULT '[]'")
        tech_cols_now = {r['name'] for r in connection.execute('PRAGMA table_info(technicians)').fetchall()}
        if 'workplace_station_name' not in tech_cols_now:
            connection.execute("ALTER TABLE technicians ADD COLUMN workplace_station_name TEXT")
        connection.execute("""CREATE TABLE IF NOT EXISTS auth_otp_codes (
            id INTEGER PRIMARY KEY AUTOINCREMENT, phone TEXT NOT NULL, code_hash TEXT NOT NULL,
            purpose TEXT NOT NULL, expires_at TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
            consumed INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_otp_phone_created ON auth_otp_codes(phone, created_at)")
        connection.execute("""CREATE TABLE IF NOT EXISTS technician_signup_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT, full_name TEXT NOT NULL, username TEXT NOT NULL UNIQUE,
            phone TEXT NOT NULL, organization_name TEXT NOT NULL, password_hash TEXT NOT NULL,
            specialties_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'PENDING',
            reviewed_by INTEGER, reviewed_at TEXT, service_company_id INTEGER,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")

        # قبل از commit، یکپارچگی کلیدهای خارجی بررسی می‌شود؛
        # در صورت وجود خطا، تغییرات مهاجرت rollback خواهند شد.
        foreign_key_errors = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        if foreign_key_errors:
            raise RuntimeError(
                f"خطای ارتباط جداول دیتابیس: {foreign_key_errors}"
            )

        connection.commit()
        connection.execute("PRAGMA foreign_keys = ON")

    except Exception:
        connection.rollback()
        connection.execute("PRAGMA foreign_keys = ON")
        raise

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

    # برای سازگاری با نسخه‌های قبلی ورودی پذیرفته می‌شود؛
    # مقدار نهایی اولویت در سرور و بر اساس ریسک/شرح خرابی محاسبه می‌شود.
    priority: Literal["فوری", "متوسط", "عادی"] | None = None

    affected_area: str = ""
    is_safety_risk: bool = False

class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=128)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class PasswordResetRequest(BaseModel):
    new_password: str = Field(min_length=8, max_length=128)


class ProfileUpdateRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    username: str = Field(min_length=3, max_length=80)


class MembershipRequestCreate(BaseModel):
    request_type: Literal["service_company", "station"]
    organization_name: str = Field(min_length=2, max_length=180)
    full_name: str = Field(min_length=2, max_length=150)
    username: str = Field(min_length=3, max_length=80)
    password: str = Field(min_length=8, max_length=128)
    phone: str = Field(min_length=8, max_length=30)
    station_id: str | None = Field(default=None, min_length=1, max_length=50)
    national_id: str | None = Field(default=None, max_length=30)


class PublicUserRegistration(BaseModel):
    role: Literal["service_manager", "station_manager", "station_operator", "technician"]
    full_name: str = Field(min_length=2, max_length=150)
    username: str = Field(min_length=3, max_length=80)
    phone: str = Field(min_length=10, max_length=30)
    password: str = Field(min_length=8, max_length=128)
    company_name: str | None = Field(default=None, max_length=180)
    station_name: str | None = Field(default=None, max_length=180)
    national_id: str | None = Field(default=None, max_length=30)
    station_id: str | None = Field(default=None, max_length=50)
    specialties: list[str] = Field(default_factory=list, max_length=20)


class MembershipRequestDecision(BaseModel):
    decision: Literal["approve", "reject"]
    reason: str | None = Field(default=None, max_length=500)


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=80)
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=150)
    role: Literal["station_manager", "station_operator", "technician"]
    station_ids: list[str] = Field(default_factory=list)
    technician_id: int | None = None


class UserUpdate(BaseModel):
    class Config:
        extra = "forbid"

    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    is_active: bool | None = None
    station_ids: list[str] | None = None


class FaultDecision(BaseModel):
    reason: str | None = None


class FaultUnableRequest(BaseModel):
    reason: str = Field(min_length=3)

class FaultStatusUpdate(BaseModel):
    status: Literal["NEW", "IN_PROGRESS", "COMPLETED"]


class TechnicianCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    phone: str | None = Field(default=None, max_length=30)
    specialty: str | None = Field(default=None, max_length=120)
    specialties: list[str] = Field(default_factory=list, max_length=20)
    username: str | None = Field(default=None, min_length=3, max_length=80)
    password: str | None = Field(default=None, min_length=8, max_length=128)


class TechnicianUpdate(BaseModel):
    full_name: str = Field(min_length=2)
    phone: str | None = None
    specialty: str | None = None
    specialties: list[str] = Field(default_factory=list, max_length=20)

class TechnicianSignupRequest(BaseModel):
    full_name: str = Field(min_length=3, max_length=150)
    username: str = Field(min_length=3, max_length=80)
    phone: str = Field(min_length=10, max_length=30)
    organization_name: str = Field(min_length=2, max_length=180)
    password: str = Field(min_length=8, max_length=128)
    specialties: list[str] = Field(min_length=1, max_length=20)

class TechnicianSignupReview(BaseModel):
    decision: Literal['approve','reject']
    service_company_id: int | None = None
    reason: str | None = None

class AdminPasswordReset(BaseModel):
    new_password: str = Field(min_length=8, max_length=128)

class StationAssetCreate(BaseModel):
    asset_type: Literal['platform','equipment','part','facility']
    name: str = Field(min_length=2, max_length=150)
    code: str | None = Field(default=None, max_length=80)
    quantity: int = Field(default=1, ge=1, le=100000)
    status: str = Field(default='ACTIVE', max_length=40)
    notes: str | None = None
    station_id: str | None = None

class OperatorCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    username: str = Field(min_length=3, max_length=80)
    password: str = Field(min_length=8, max_length=128)
    phone: str | None = Field(default=None, max_length=30)
    station_id: str | None = None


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


class ServiceCompanyCreate(BaseModel):
    company_name: str = Field(min_length=2, max_length=180)
    national_id: str | None = Field(default=None, max_length=30)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=120)
    address: str | None = None


class ServiceCompanyUpdate(BaseModel):
    company_name: str | None = Field(default=None, min_length=2, max_length=180)
    national_id: str | None = Field(default=None, max_length=30)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=120)
    address: str | None = None
    is_active: bool | None = None


class StationServiceContractCreate(BaseModel):
    station_id: str = Field(min_length=1)
    service_company_id: int = Field(gt=0)
    start_date: str | None = None
    notes: str | None = None


class ServiceCompanyManagerCreate(BaseModel):
    username: str = Field(min_length=3, max_length=80)
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=150)



class SubscriptionPlanCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    account_type: Literal["service_company", "station"]
    billing_cycle: Literal["monthly", "yearly"]
    duration_days: int = Field(gt=0, le=3660)
    price_amount: int = Field(ge=0)
    currency: str = Field(default="IRR", min_length=3, max_length=8)
    description: str | None = None
    is_active: bool = True
    tier_code: Literal["free", "pro", "enterprise"] = "free"
    station_limit: int = Field(default=1, ge=1, le=100000)


class SubscriptionPlanUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    duration_days: int | None = Field(default=None, gt=0, le=3660)
    price_amount: int | None = Field(default=None, ge=0)
    description: str | None = None
    is_active: bool | None = None
    tier_code: Literal["free", "pro", "enterprise"] | None = None
    station_limit: int | None = Field(default=None, ge=1, le=100000)


class SubscriptionCodeCreate(BaseModel):
    account_type: Literal["service_company", "station"]
    account_id: str = Field(min_length=1, max_length=80)
    plan_id: int = Field(gt=0)
    expires_in_days: int = Field(default=7, ge=1, le=365)


class SubscriptionCodeRedeem(BaseModel):
    code: str = Field(min_length=8, max_length=100)


class AdminSubscriptionActivation(BaseModel):
    start_date: str | None = None
    notes: str | None = None


class SubscriptionCreate(BaseModel):
    discount_code: str | None = None
    account_type: Literal["service_company", "station"]
    account_id: int | str
    plan_id: int = Field(gt=0)
    start_date: str | None = None
    notes: str | None = None


class SubscriptionRenew(BaseModel):
    plan_id: int | None = Field(default=None, gt=0)
    start_date: str | None = None
    notes: str | None = None


class InvoicePaymentUpdate(BaseModel):
    payment_method: str = Field(default="manual", min_length=2, max_length=40)
    reference: str | None = Field(default=None, max_length=120)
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
            SELECT id, username, full_name, role, technician_id, is_active,
                   token_version, service_company_id, is_platform_admin,
                   (SELECT is_active FROM service_companies
                    WHERE id = users.service_company_id) AS service_company_is_active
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

        if (user["role"] in ("service_manager", "technician")
                and not user["is_platform_admin"]
                and user["service_company_id"] is not None
                and user["service_company_is_active"] != 1):
            raise HTTPException(status_code=403, detail="شرکت خدماتی مرتبط با این حساب غیرفعال است.")

        if int(payload.get("ver", 0)) != int(user["token_version"] or 0):
            raise HTTPException(
                status_code=401,
                detail="نشست ورود باطل شده است؛ لطفاً دوباره وارد شوید."
            )

        return dict(user)

    finally:
        connection.close()



# =========================================================
# مدیریت نقش‌ها و سطح دسترسی کاربران
# =========================================================

USER_ROLES = {
    "service_manager",
    "station_manager",
    "station_operator",
    "technician",
}



def require_roles(*allowed_roles: str):

    def role_checker(
        current_user: dict = Depends(get_current_user)
    ):
        if current_user.get("is_platform_admin"):
            return current_user
        if current_user["role"] not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail="شما اجازه دسترسی به این بخش را ندارید."
            )

        return current_user

    return role_checker



@app.get("/manager-only", dependencies=[Depends(get_current_user)])
def manager_only(
    current_user: dict = Depends(
        require_roles("service_manager")
    )
):
    return {
        "message": "دسترسی مدیر شرکت خدماتی تأیید شد."
    }


@app.post('/public/technician-signup-requests', status_code=201)
def public_technician_signup(data: TechnicianSignupRequest):
    phone=re.sub(r'\D','',data.phone)
    if not re.fullmatch(r'09\d{9}',phone): raise HTTPException(422,'شماره همراه معتبر نیست.')
    specialties=list(dict.fromkeys(x.strip() for x in data.specialties if x.strip()))
    if not specialties: raise HTTPException(422,'حداقل یک تخصص انتخاب کنید.')
    con=get_connection()
    try:
        if con.execute('SELECT 1 FROM users WHERE username=? COLLATE NOCASE',(data.username.strip(),)).fetchone(): raise HTTPException(409,'نام کاربری قبلاً ثبت شده است.')
        cur=con.execute('INSERT INTO technician_signup_requests(full_name,username,phone,organization_name,password_hash,specialties_json) VALUES(?,?,?,?,?,?)',(data.full_name.strip(),data.username.strip(),phone,data.organization_name.strip(),hash_password(data.password),json.dumps(specialties,ensure_ascii=False)))
        con.commit();return {'request_id':cur.lastrowid,'message':'درخواست ثبت‌نام تکنسین برای بررسی مدیر سامانه ارسال شد.'}
    finally: con.close()

@app.get('/admin/technician-signup-requests', dependencies=[Depends(get_current_user)])
def list_technician_signup_requests(current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user);con=get_connection()
    try:
        rows=con.execute("SELECT id,full_name,username,phone,organization_name,specialties_json,status,created_at FROM technician_signup_requests ORDER BY id DESC").fetchall()
        return {'requests':[dict(r) for r in rows]}
    finally:con.close()

@app.post('/admin/technician-signup-requests/{request_id}/review', dependencies=[Depends(get_current_user)])
def review_technician_signup_request(request_id:int,data:TechnicianSignupReview,current_user:dict=Depends(get_current_user)):
    require_platform_admin(current_user);con=get_connection()
    try:
        con.execute('BEGIN IMMEDIATE');r=con.execute("SELECT * FROM technician_signup_requests WHERE id=? AND status='PENDING'",(request_id,)).fetchone()
        if not r:raise HTTPException(404,'درخواست در انتظار بررسی پیدا نشد.')
        if data.decision=='reject':
            con.execute("UPDATE technician_signup_requests SET status='REJECTED',password_hash='REDACTED',reviewed_by=?,reviewed_at=? WHERE id=?",(current_user['id'],iran_now(),request_id));con.commit();return {'message':'درخواست رد شد.'}
        if not data.service_company_id:raise HTTPException(422,'برای تأیید، شرکت خدماتی را انتخاب کنید.')
        company=con.execute('SELECT id FROM service_companies WHERE id=? AND is_active=1',(data.service_company_id,)).fetchone()
        if not company:raise HTTPException(404,'شرکت خدماتی فعال پیدا نشد.')
        if con.execute('SELECT 1 FROM users WHERE username=? COLLATE NOCASE',(r['username'],)).fetchone():raise HTTPException(409,'نام کاربری قبلاً استفاده شده است.')
        specialties=json.loads(r['specialties_json']);cur=con.execute('INSERT INTO technicians(full_name,phone,specialty,service_company_id,specialties_json) VALUES(?,?,?,?,?)',(r['full_name'],r['phone'],', '.join(specialties),data.service_company_id,r['specialties_json']))
        con.execute("INSERT INTO users(username,password_hash,full_name,role,technician_id,is_active,created_at,service_company_id,phone) VALUES(?,?,?,'technician',?,1,?,?,?)",(r['username'],r['password_hash'],r['full_name'],cur.lastrowid,iran_now(),data.service_company_id,r['phone']))
        con.execute("UPDATE technician_signup_requests SET status='APPROVED',password_hash='REDACTED',reviewed_by=?,reviewed_at=?,service_company_id=? WHERE id=?",(current_user['id'],iran_now(),data.service_company_id,request_id));con.commit();return {'message':'حساب تکنسین ساخته و به شرکت متصل شد.','technician_id':cur.lastrowid}
    except Exception:con.rollback();raise
    finally:con.close()

@app.post('/auth/otp/request')
def request_login_otp(data: dict):
    phone=re.sub(r'\D','',str(data.get('phone','')))
    purpose=str(data.get('purpose','login'))
    if purpose not in ('login','password_reset'): raise HTTPException(422,'نوع درخواست کد معتبر نیست.')
    if not re.fullmatch(r'09\d{9}',phone): raise HTTPException(422,'شماره همراه معتبر نیست.')
    if purpose == 'password_reset': require_password_reset_enabled()
    require_sms_available()
    con=get_connection()
    try:
        user=con.execute("SELECT id FROM users WHERE is_active=1 AND (username=? OR phone=? OR technician_id IN (SELECT id FROM technicians WHERE phone=?))",(phone,phone,phone)).fetchone()
        if not user: raise HTTPException(404,'حساب فعالی با این شماره/نام کاربری پیدا نشد.')
        recent=con.execute("SELECT COUNT(*) n FROM auth_otp_codes WHERE phone=? AND created_at >= datetime('now','-10 minutes')",(phone,)).fetchone()['n']
        if recent>=5: raise HTTPException(429,'تعداد درخواست کد بیش از حد مجاز است. کمی بعد تلاش کنید.')
        code=f'{secrets.randbelow(1000000):06d}'; digest=hashlib.sha256(code.encode()).hexdigest()
        con.execute("INSERT INTO auth_otp_codes(phone,code_hash,purpose,expires_at) VALUES(?,?,?,?)",(phone,digest,purpose,(datetime.utcnow()+timedelta(minutes=2)).isoformat()))
        # ذخیره فقط پس از تحویل موفق (یا در حالت توسعه) نهایی می‌شود.
        if not env_flag('OTP_DEV_MODE'):
            send_sms(phone, f'کد تأیید سوختینو: {code}')
            con.commit()
            return {'message':'کد تأیید ارسال شد.'}
        con.commit()
        if env_flag('OTP_DEV_MODE'): return {'message':'کد آزمایشی ایجاد شد. ارسال پیامک واقعی فعال نیست.','development_code':code}
    finally: con.close()

@app.post('/auth/otp/verify')
def verify_login_otp(data: dict):
    phone=re.sub(r'\D','',str(data.get('phone',''))); code=re.sub(r'\D','',str(data.get('code',''))); purpose=str(data.get('purpose','login'))
    if purpose not in ('login','password_reset'): raise HTTPException(422,'نوع درخواست کد معتبر نیست.')
    if not re.fullmatch(r'09\d{9}',phone) or not re.fullmatch(r'\d{6}',code): raise HTTPException(422,'شماره یا کد واردشده معتبر نیست.')
    if purpose == 'password_reset': require_password_reset_enabled()
    require_sms_available()
    con=get_connection()
    try:
        row=con.execute("SELECT * FROM auth_otp_codes WHERE phone=? AND purpose=? AND consumed=0 ORDER BY id DESC LIMIT 1",(phone,purpose)).fetchone()
        if not row or datetime.fromisoformat(row['expires_at'])<datetime.utcnow(): raise HTTPException(400,'کد منقضی شده یا وجود ندارد.')
        if row['attempts']>=5: raise HTTPException(429,'تعداد تلاش بیش از حد مجاز است.')
        if not secrets.compare_digest(row['code_hash'],hashlib.sha256(code.encode()).hexdigest()):
            con.execute('UPDATE auth_otp_codes SET attempts=attempts+1 WHERE id=?',(row['id'],));con.commit();raise HTTPException(400,'کد واردشده صحیح نیست.')
        user=con.execute('SELECT * FROM users WHERE is_active=1 AND (username=? OR phone=? OR technician_id IN (SELECT id FROM technicians WHERE phone=?))',(phone,phone,phone)).fetchone()
        if not user: raise HTTPException(401,'حساب فعال پیدا نشد.')
        if purpose == 'password_reset':
            return {'verified': True, 'message': 'کد تأیید شد؛ اکنون رمز جدید را ثبت کنید.'}
        con.execute('UPDATE auth_otp_codes SET consumed=1 WHERE id=?',(row['id'],));con.commit()
        token=create_access_token(user['id'],user['role'],user['token_version'] or 0)
        return {'access_token':token,'token_type':'bearer','user':{'id':user['id'],'username':user['username'],'full_name':user['full_name'],'role':user['role'],'technician_id':user['technician_id'],'is_platform_admin':bool(user['is_platform_admin'])}}
    finally: con.close()



@app.post("/auth/password-reset")
def reset_password_with_otp(data: dict):
    """Reset an account password using the most recent unconsumed OTP."""
    require_password_reset_enabled()
    phone = re.sub(r'\D', '', str(data.get('phone', '')))
    code = re.sub(r'\D', '', str(data.get('code', '')))
    new_password = str(data.get('new_password', ''))
    if not re.fullmatch(r'09\d{9}', phone) or not re.fullmatch(r'\d{6}', code):
        raise HTTPException(422, "شماره یا کد واردشده معتبر نیست.")
    if len(new_password) < 8 or len(new_password) > 128:
        raise HTTPException(422, "رمز عبور باید حداقل ۸ و حداکثر ۱۲۸ نویسه باشد.")
    con = get_connection()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute(
            "SELECT * FROM auth_otp_codes WHERE phone=? AND purpose='password_reset' AND consumed=0 ORDER BY id DESC LIMIT 1",
            (phone,)
        ).fetchone()
        if not row or datetime.fromisoformat(row["expires_at"]) < datetime.utcnow():
            raise HTTPException(400, "کد منقضی شده یا وجود ندارد.")
        if row["attempts"] >= 5:
            raise HTTPException(429, "تعداد تلاش بیش از حد مجاز است.")
        if not secrets.compare_digest(row["code_hash"], hashlib.sha256(code.encode()).hexdigest()):
            con.execute("UPDATE auth_otp_codes SET attempts=attempts+1 WHERE id=?", (row["id"],))
            con.commit()
            raise HTTPException(400, "کد واردشده صحیح نیست.")
        user = con.execute(
            "SELECT id FROM users WHERE is_active=1 AND (phone=? OR username=? OR technician_id IN (SELECT id FROM technicians WHERE phone=?))",
            (phone, phone, phone)
        ).fetchone()
        if not user:
            raise HTTPException(404, "حساب فعال پیدا نشد.")
        con.execute("UPDATE users SET password_hash=?, token_version=COALESCE(token_version,0)+1 WHERE id=?",
                    (hash_password(new_password), user["id"]))
        con.execute("UPDATE auth_otp_codes SET consumed=1 WHERE id=?", (row["id"],))
        con.commit()
        return {"message": "رمز عبور با موفقیت تغییر کرد."}
    except HTTPException:
        if con.in_transaction:
            con.rollback()
        raise
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def find_login_users(connection, identifier: str) -> list:
    """کاربران فعال منطبق: ابتدا نام کاربری، سپس شماره‌ی کاربر یا تعمیرکار."""
    by_username = connection.execute(
        "SELECT * FROM users WHERE is_active = 1 AND username = ?", (identifier,)
    ).fetchall()
    by_phone = connection.execute("""
        SELECT * FROM users
        WHERE is_active = 1 AND (
            phone = ? OR technician_id IN (SELECT id FROM technicians WHERE phone = ?)
        )
    """, (identifier, identifier)).fetchall()
    seen = {row["id"] for row in by_username}
    return list(by_username) + [row for row in by_phone if row["id"] not in seen]


def require_password_reset_enabled():
    if not env_flag("SOOKHTYAR_PASSWORD_RESET_ENABLED"):
        raise HTTPException(503, "بازیابی رمز عبور فعلاً غیرفعال است. با مدیر سامانه تماس بگیرید.")


def require_sms_available():
    if not (env_flag("SOOKHTYAR_SMS_ENABLED") or env_flag("OTP_DEV_MODE")):
        raise HTTPException(503, "ارسال پیامکی فعلاً غیرفعال است.")


def env_flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() == "true"


def send_sms(phone: str, message: str) -> None:
    """محل اتصال سرویس پیامک؛ پس از انتخاب ارائه‌دهنده همین تابع را پیاده‌سازی کنید."""
    raise HTTPException(503, "سرویس‌دهنده‌ی پیامک هنوز تنظیم نشده است.")


@app.post("/auth/login")
def login(data: LoginRequest):
    connection = get_connection()

    try:
        identifier = data.username.strip().translate(FA_DIGITS)
        user = next(
            (
                candidate for candidate in find_login_users(connection, identifier)
                if verify_password(data.password, candidate["password_hash"])
            ),
            None
        )

        if user is None:
            raise HTTPException(
                status_code=401,
                detail="نام کاربری یا رمز عبور اشتباه است."
            )

        _sessions(connection)
        connection.execute("INSERT INTO user_sessions(user_id, login_at) VALUES (?, ?)", (user["id"], iran_now()))
        connection.commit()

        token = create_access_token(
            user["id"],
            user["role"],
            user["token_version"] if "token_version" in user.keys() else 0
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
                "technician_id": user["technician_id"],
                "is_platform_admin": bool(user["is_platform_admin"])
            }
        }

    finally:
        connection.close()


@app.get("/auth/me", dependencies=[Depends(get_current_user)])
def get_my_profile(
    current_user: dict = Depends(get_current_user)
):
    return current_user


@app.put("/auth/profile", dependencies=[Depends(get_current_user)])
def update_my_profile(data: ProfileUpdateRequest, current_user: dict = Depends(get_current_user)):
    connection = get_connection()
    try:
        existing = connection.execute(
            "SELECT id FROM users WHERE username = ? COLLATE NOCASE AND id != ?",
            (data.username.strip(), current_user["id"])
        ).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="این نام کاربری قبلاً استفاده شده است.")
        connection.execute(
            "UPDATE users SET full_name = ?, username = ? WHERE id = ?",
            (data.full_name.strip(), data.username.strip(), current_user["id"])
        )
        connection.commit()
        return {"message": "اطلاعات حساب به‌روزرسانی شد.", "full_name": data.full_name.strip(), "username": data.username.strip()}
    except HTTPException:
        connection.rollback()
        raise
    except Exception:
        connection.rollback()
        raise HTTPException(status_code=500, detail="ذخیره اطلاعات حساب انجام نشد.")
    finally:
        connection.close()


@app.post("/auth/change-password", dependencies=[Depends(get_current_user)])
def change_own_password(
    data: PasswordChangeRequest,
    current_user: dict = Depends(get_current_user)
):
    """تغییر رمز توسط خود کاربر با تأیید رمز فعلی."""
    connection = get_connection()
    try:
        user = connection.execute(
            "SELECT password_hash FROM users WHERE id = ? AND is_active = 1",
            (current_user["id"],)
        ).fetchone()
        if user is None:
            raise HTTPException(status_code=401, detail="حساب کاربری فعال نیست.")

        if not verify_password(data.current_password, user["password_hash"]):
            raise HTTPException(status_code=400, detail="رمز عبور فعلی صحیح نیست.")

        if verify_password(data.new_password, user["password_hash"]):
            raise HTTPException(status_code=400, detail="رمز جدید باید با رمز فعلی متفاوت باشد.")

        connection.execute(
            "UPDATE users SET password_hash = ?, token_version = token_version + 1 WHERE id = ?",
            (hash_password(data.new_password), current_user["id"])
        )
        connection.commit()
        return {"message": "رمز عبور با موفقیت تغییر کرد."}
    except HTTPException:
        connection.rollback()
        raise
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


# =========================================================
# صفحه اصلی سامانه
# =========================================================

@app.get("/")
def home():
    return RedirectResponse(
        url="/site/index.html",
        status_code=302
    )


@app.get("/app")
def application_home():
    html_path = Path(__file__).resolve().parent.parent / "index.html"
    return FileResponse(html_path)




# =========================================================
# مدیریت جایگاه‌ها و کنترل دسترسی کاربران
# =========================================================

def has_station_access(connection, station_id: str, current_user: dict) -> bool:
    """
    بررسی دسترسی کاربر به یک جایگاه بر اساس نقش و ارتباط‌های ثبت‌شده.
    """

    role = current_user["role"]

    if current_user.get("is_platform_admin"):
        return True

    if role in ("station_manager", "station_operator"):
        access = connection.execute("""
            SELECT 1
            FROM user_stations
            WHERE user_id = ?
              AND station_id = ?
        """, (current_user["id"], station_id)).fetchone()

        return access is not None

    if role == "service_manager":
        if current_user.get("is_platform_admin"):
            return True
        access = connection.execute("""
            SELECT 1
            FROM station_service_contracts c
            JOIN service_companies sc ON sc.id = c.service_company_id
            WHERE c.station_id = ?
              AND c.service_company_id = ?
              AND c.status = 'ACTIVE'
              AND sc.is_active = 1
        """, (station_id, current_user.get("service_company_id"))).fetchone()
        return access is not None

    if role == "technician":
        access = connection.execute("""
            SELECT 1
            FROM fault_assignments fa
            JOIN fault_reports fr ON fr.id = fa.fault_id
            WHERE fa.technician_id = ?
              AND fr.station_id = ?
              AND fa.ended_at IS NULL
              AND fr.status != 'COMPLETED'
        """, (
            current_user["technician_id"],
            station_id
        )).fetchone()

        return access is not None

    return False


# =========================================================
# مدیریت شرکت‌های خدماتی و قراردادهای جایگاه
# =========================================================

def require_platform_admin(current_user: dict):
    if not current_user.get("is_platform_admin"):
        raise HTTPException(status_code=403, detail="این عملیات فقط برای مدیر کل سوختینو مجاز است.")


TIER_RANK = {"free": 0, "pro": 1, "enterprise": 2}
TIER_FEATURES = {
    "free": {"basic_faults", "basic_notifications"},
    "pro": {"basic_faults", "basic_notifications", "maintenance", "reports", "exports", "technician_management", "advanced_notifications", "monitoring", "operator_management"},
    "enterprise": {"basic_faults", "basic_notifications", "maintenance", "reports", "exports", "technician_management", "advanced_notifications", "monitoring", "operator_management", "advanced_analytics", "bulk_operations", "integrations"},
}


def get_user_subscription_tier(connection, current_user: dict) -> tuple[str, int]:
    """Return highest currently-active tier for the user's own company/stations; no subscription means Free."""
    if current_user.get("is_platform_admin"):
        return "enterprise", 100000
    today = datetime.now(IRAN_TZ).date().isoformat()
    role = current_user.get("role")
    rows = []
    if role in ("service_manager", "technician") and current_user.get("service_company_id"):
        rows = connection.execute("""
            SELECT p.tier_code, p.station_limit FROM subscriptions s
            JOIN subscription_plans p ON p.id=s.plan_id
            WHERE s.account_type='service_company' AND s.account_id=?
              AND s.status='ACTIVE' AND s.start_date<=? AND s.end_date>=?
        """, (str(current_user["service_company_id"]), today, today)).fetchall()
    elif role in ("station_manager", "station_operator"):
        rows = connection.execute("""
            SELECT p.tier_code, p.station_limit FROM subscriptions s
            JOIN subscription_plans p ON p.id=s.plan_id
            JOIN user_stations us ON us.station_id=s.account_id
            WHERE s.account_type='station' AND us.user_id=?
              AND s.status='ACTIVE' AND s.start_date<=? AND s.end_date>=?
        """, (current_user["id"], today, today)).fetchall()
    tiers = [(r["tier_code"] or "free", int(r["station_limit"] or 1)) for r in rows]
    if not tiers:
        return "free", 1
    return max(tiers, key=lambda x: TIER_RANK.get(x[0], 0))


def require_subscription_feature(feature: str):
    def feature_checker(current_user: dict = Depends(get_current_user)):
        if current_user.get("is_platform_admin"):
            return current_user
        connection = get_connection()
        try:
            tier, _ = get_user_subscription_tier(connection, current_user)
            needed = "advanced_analytics" if (feature in ("reports", "exports") and current_user.get("role") == "service_manager") or (feature == "exports" and current_user.get("role") == "station_manager") else feature
            if needed not in TIER_FEATURES.get(tier, TIER_FEATURES["free"]):
                raise HTTPException(
                    status_code=402,
                    detail=f"این قابلیت در طرح فعلی شما فعال نیست. برای استفاده از این بخش، {'اشتراک سازمانی' if needed == 'advanced_analytics' else 'اشتراک Pro یا سازمانی'} تهیه کنید. (طرح فعلی: {tier})"
                )
            return current_user
        finally:
            connection.close()
    return feature_checker


@app.get("/service-companies", dependencies=[Depends(require_roles("service_manager"))])
def list_service_companies(current_user: dict = Depends(get_current_user)):
    connection = get_connection()
    try:
        if current_user.get("is_platform_admin"):
            rows = connection.execute("""
                SELECT sc.*,
                    (SELECT COUNT(*) FROM station_service_contracts c
                     WHERE c.service_company_id = sc.id AND c.status = 'ACTIVE') AS active_stations,
                    (SELECT COUNT(*) FROM technicians t
                     WHERE t.service_company_id = sc.id) AS technician_count
                FROM service_companies sc ORDER BY sc.id
            """).fetchall()
        else:
            rows = connection.execute("""
                SELECT sc.*,
                    (SELECT COUNT(*) FROM station_service_contracts c
                     WHERE c.service_company_id = sc.id AND c.status = 'ACTIVE') AS active_stations,
                    (SELECT COUNT(*) FROM technicians t
                     WHERE t.service_company_id = sc.id) AS technician_count
                FROM service_companies sc
                WHERE sc.id = ?
            """, (current_user.get("service_company_id"),)).fetchall()
        return {"total": len(rows), "companies": [dict(r) for r in rows]}
    finally:
        connection.close()


@app.get("/service-companies/me", dependencies=[Depends(require_roles("service_manager"))])
def get_my_service_company(current_user: dict = Depends(get_current_user)):
    if current_user.get("is_platform_admin") or not current_user.get("service_company_id"):
        raise HTTPException(status_code=403, detail="این حساب به یک شرکت خدماتی عملیاتی متصل نیست.")
    connection = get_connection()
    try:
        row = connection.execute("""SELECT id, company_name, national_id, phone, email, address, is_active, created_at
                                   FROM service_companies WHERE id = ?""",
                                 (current_user["service_company_id"],)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="شرکت خدماتی پیدا نشد.")
        return dict(row)
    finally:
        connection.close()


@app.put("/service-companies/me", dependencies=[Depends(require_roles("service_manager"))])
def update_my_service_company(data: ServiceCompanyUpdate, current_user: dict = Depends(get_current_user)):
    if current_user.get("is_platform_admin") or not current_user.get("service_company_id"):
        raise HTTPException(status_code=403, detail="ویرایش اطلاعات شرکت برای این حساب مجاز نیست.")
    updates = data.model_dump(exclude_unset=True)
    # مدیر شرکت مجاز به تغییر وضعیت فعال/غیرفعال شرکت یا شناسه ملی نیست.
    updates.pop("is_active", None)
    updates.pop("national_id", None)
    if not updates:
        raise HTTPException(status_code=422, detail="اطلاعات قابل ویرایشی ارسال نشده است.")
    allowed = {"company_name", "phone", "email", "address"}
    if set(updates) - allowed:
        raise HTTPException(status_code=422, detail="فیلد ارسالی مجاز نیست.")
    connection = get_connection()
    try:
        assignments = ", ".join(f"{key} = ?" for key in updates)
        values = [value.strip() if isinstance(value, str) else value for value in updates.values()]
        connection.execute(f"UPDATE service_companies SET {assignments} WHERE id = ?",
                           (*values, current_user["service_company_id"]))
        connection.commit()
        return {"message": "اطلاعات شرکت خدماتی به‌روزرسانی شد."}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.post("/service-companies", status_code=201, dependencies=[Depends(require_roles("service_manager"))])
def create_service_company(data: ServiceCompanyCreate, current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user)
    connection = get_connection()
    try:
        cursor = connection.execute("""
            INSERT INTO service_companies
                (company_name, national_id, phone, email, address)
            VALUES (?, ?, ?, ?, ?)
        """, (data.company_name.strip(), data.national_id, data.phone, data.email, data.address))
        connection.commit()
        return {"message": "شرکت خدماتی با موفقیت ثبت شد.", "company_id": cursor.lastrowid}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.put("/service-companies/{company_id}", dependencies=[Depends(require_roles("service_manager"))])
def update_service_company(company_id: int, data: ServiceCompanyUpdate, current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user)
    connection = get_connection()
    try:
        company = connection.execute("SELECT id FROM service_companies WHERE id = ?", (company_id,)).fetchone()
        if not company:
            raise HTTPException(status_code=404, detail="شرکت خدماتی پیدا نشد.")
        updates = data.model_dump(exclude_unset=True)
        if not updates:
            return {"message": "تغییری برای ذخیره وجود ندارد."}
        columns = []
        values = []
        for key, value in updates.items():
            columns.append(f"{key} = ?")
            values.append(int(value) if key == "is_active" and value is not None else value)
        values.append(company_id)
        connection.execute(f"UPDATE service_companies SET {', '.join(columns)} WHERE id = ?", values)
        connection.commit()
        return {"message": "اطلاعات شرکت به‌روزرسانی شد.", "company_id": company_id}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.get("/station-service-contracts", dependencies=[Depends(require_roles("service_manager"))])
def list_station_service_contracts(current_user: dict = Depends(get_current_user)):
    connection = get_connection()
    try:
        query = """
            SELECT c.*, s.station_name, sc.company_name
            FROM station_service_contracts c
            JOIN stations s ON s.station_id = c.station_id
            JOIN service_companies sc ON sc.id = c.service_company_id
        """
        params = []
        if not current_user.get("is_platform_admin"):
            query += " WHERE c.service_company_id = ?"
            params.append(current_user.get("service_company_id"))
        query += " ORDER BY c.id DESC"
        rows = connection.execute(query, params).fetchall()
        return {"total": len(rows), "contracts": [dict(r) for r in rows]}
    finally:
        connection.close()


@app.post("/station-service-contracts", status_code=201, dependencies=[Depends(require_roles("service_manager"))])
def create_or_change_station_contract(data: StationServiceContractCreate, current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user)
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        station = connection.execute("SELECT station_id FROM stations WHERE station_id = ?", (data.station_id,)).fetchone()
        company = connection.execute("SELECT id, is_active FROM service_companies WHERE id = ?", (data.service_company_id,)).fetchone()
        if not station:
            raise HTTPException(status_code=404, detail="جایگاه پیدا نشد.")
        if not company or not company["is_active"]:
            raise HTTPException(status_code=400, detail="شرکت خدماتی وجود ندارد یا غیرفعال است.")
        start_date = data.start_date or datetime.now(IRAN_TZ).date().isoformat()
        try:
            parsed_start_date = datetime.strptime(start_date, "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="تاریخ شروع باید با قالب YYYY-MM-DD باشد.")
        if parsed_start_date > datetime.now(IRAN_TZ).date():
            raise HTTPException(status_code=400, detail="تاریخ شروع قرارداد نمی‌تواند در آینده باشد.")

        current = connection.execute("""
            SELECT id, service_company_id, start_date FROM station_service_contracts
            WHERE station_id = ? AND status = 'ACTIVE'
        """, (data.station_id,)).fetchone()
        if current and current["service_company_id"] == data.service_company_id:
            raise HTTPException(status_code=409, detail="این شرکت هم‌اکنون طرف قرارداد فعال این جایگاه است.")
        if current:
            try:
                current_start_date = datetime.strptime(current["start_date"], "%Y-%m-%d").date()
            except (TypeError, ValueError):
                current_start_date = datetime.min.date()
            if parsed_start_date < current_start_date:
                raise HTTPException(status_code=400, detail="تاریخ شروع قرارداد جدید نمی‌تواند قبل از شروع قرارداد فعال فعلی باشد.")
            open_faults = connection.execute("""
                SELECT id, workflow_status
                FROM fault_reports
                WHERE station_id = ?
                  AND service_company_id = ?
                  AND workflow_status NOT IN ('COMPLETED', 'REJECTED', 'CANCELLED')
            """, (data.station_id, current["service_company_id"])).fetchall()
            if open_faults:
                fault_ids = ", ".join(str(row["id"]) for row in open_faults)
                raise HTTPException(
                    status_code=409,
                    detail=f"تغییر شرکت تا تعیین تکلیف درخواست‌های باز امکان‌پذیر نیست. شناسه درخواست‌ها: {fault_ids}"
                )
            previous_end_date = (
                parsed_start_date - timedelta(days=1)
                if parsed_start_date > current_start_date
                else parsed_start_date
            )
            connection.execute("""
                UPDATE station_service_contracts
                SET status = 'ENDED', end_date = ?
                WHERE id = ?
            """, (previous_end_date.isoformat(), current["id"]))
        cursor = connection.execute("""
            INSERT INTO station_service_contracts
                (station_id, service_company_id, start_date, status, notes)
            VALUES (?, ?, ?, 'ACTIVE', ?)
        """, (data.station_id, data.service_company_id, start_date, data.notes))
        connection.commit()
        return {
            "message": "قرارداد فعال جایگاه با موفقیت ثبت شد.",
            "contract_id": cursor.lastrowid,
            "previous_contract_id": current["id"] if current else None
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.post("/service-companies/{company_id}/manager", status_code=201, dependencies=[Depends(require_roles("service_manager"))])
def create_company_manager(company_id: int, data: ServiceCompanyManagerCreate, current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user)
    connection = get_connection()
    try:
        company = connection.execute("SELECT id, is_active FROM service_companies WHERE id = ?", (company_id,)).fetchone()
        if not company or not company["is_active"]:
            raise HTTPException(status_code=404, detail="شرکت فعال پیدا نشد.")
        cursor = connection.execute("""
            INSERT INTO users
                (username, password_hash, full_name, role, technician_id, is_active,
                 token_version, created_at, service_company_id, is_platform_admin)
            VALUES (?, ?, ?, 'service_manager', NULL, 1, 0, ?, ?, 0)
        """, (data.username.strip(), hash_password(data.password), data.full_name.strip(), iran_now(), company_id))
        connection.commit()
        return {"message": "حساب مدیر شرکت ایجاد شد.", "user_id": cursor.lastrowid}
    except Exception as exc:
        connection.rollback()
        if "UNIQUE constraint failed: users.username" in str(exc):
            raise HTTPException(status_code=409, detail="این نام کاربری قبلاً ثبت شده است.")
        raise
    finally:
        connection.close()



# =========================================================
# مدیریت اشتراک‌ها، پلن‌ها و صورتحساب‌ها (بدون درگاه پرداخت)
# =========================================================


def get_subscription_recipient_ids(connection, account_type: str, account_id: str):
    if account_type == "service_company":
        rows = connection.execute("""
            SELECT id FROM users
            WHERE is_active = 1 AND service_company_id = ?
        """, (int(account_id),)).fetchall()
    else:
        rows = connection.execute("""
            SELECT u.id FROM users u
            JOIN user_stations us ON us.user_id = u.id
            WHERE us.station_id = ? AND u.is_active = 1
        """, (account_id,)).fetchall()
    recipients = {row["id"] for row in rows}
    recipients.update(row["id"] for row in connection.execute(
        "SELECT id FROM users WHERE is_platform_admin=1 AND is_active=1"
    ).fetchall())
    return sorted(recipients)



def ensure_subscription_account_access(connection, account_type: str, account_id: str, current_user: dict):
    if current_user.get("is_platform_admin"):
        return
    if current_user["role"] == "service_manager":
        if account_type == "service_company" and str(current_user.get("service_company_id")) == str(account_id):
            return
    elif current_user["role"] == "station_manager":
        if account_type == "station":
            linked = connection.execute("""
                SELECT 1 FROM user_stations WHERE user_id = ? AND station_id = ?
            """, (current_user["id"], account_id)).fetchone()
            if linked:
                return
    raise HTTPException(status_code=403, detail="به اشتراک این حساب دسترسی ندارید.")


def add_calendar_months(source_date, months: int):
    month_index = source_date.month - 1 + months
    year = source_date.year + month_index // 12
    month = month_index % 12 + 1
    day = min(source_date.day, calendar.monthrange(year, month)[1])
    return source_date.replace(year=year, month=month, day=day)


def plan_end_date(start_date, plan_row):
    if plan_row["billing_cycle"] == "monthly":
        return add_calendar_months(start_date, 1) - timedelta(days=1)
    if plan_row["billing_cycle"] == "yearly":
        return add_calendar_months(start_date, 12) - timedelta(days=1)
    return start_date + timedelta(days=int(plan_row["duration_days"]) - 1)


def create_invoice_for_subscription(connection, subscription_id, plan_row, start_date, end_date, notes=None):
    issue_date = datetime.now(IRAN_TZ).date()
    due_date = issue_date + timedelta(days=7)
    cursor = connection.execute("""
        INSERT INTO invoices (
            subscription_id, invoice_number, amount, currency, status,
            issue_date, due_date, coverage_start_date, coverage_end_date, notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        subscription_id, f"TMP-{datetime.now(IRAN_TZ).strftime('%Y%m%d%H%M%S%f')}", int(plan_row["price_amount"]),
        plan_row["currency"], "UNPAID", issue_date.isoformat(),
        due_date.isoformat(), start_date.isoformat(), end_date.isoformat(), notes
    ))
    invoice_id = cursor.lastrowid
    invoice_number = f"SY-{issue_date.strftime('%Y%m%d')}-{invoice_id:06d}"
    # Only the explicit Free tier auto-activates; paid tiers always require admin approval or a code,
    # even if an administrator accidentally configures their amount as zero.
    status = "PAID" if (plan_row["tier_code"] or "free") == "free" else "UNPAID"
    connection.execute("""
        UPDATE invoices
        SET invoice_number = ?, status = ?, paid_at = CASE WHEN ? = 'PAID' THEN ? ELSE NULL END,
            payment_method = CASE WHEN ? = 'PAID' THEN 'free' ELSE NULL END
        WHERE id = ?
    """, (invoice_number, status, status, iran_now(), status, invoice_id))
    if status == "PAID":
        connection.execute("""
            UPDATE subscriptions SET status = 'ACTIVE', start_date = ?, end_date = ?
            WHERE id = ?
        """, (start_date.isoformat(), end_date.isoformat(), subscription_id))
    return invoice_id


def refresh_subscription_statuses(connection):
    today = datetime.now(IRAN_TZ).date().isoformat()
    connection.execute("""
        UPDATE subscriptions
        SET status = 'EXPIRED'
        WHERE status = 'ACTIVE' AND end_date < ?
    """, (today,))


@app.get("/public/subscription/plans")
def list_public_subscription_plans():
    """تعرفه‌های فعال منتشرشده برای نمایش در وب‌سایت عمومی؛ بدون افشای پلن‌های غیرفعال."""
    connection = get_connection()
    try:
        rows = connection.execute("""
            SELECT id, name, account_type, billing_cycle, duration_days,
                   price_amount, currency, description
            FROM subscription_plans WHERE is_active = 1
            ORDER BY account_type, billing_cycle, price_amount
        """).fetchall()
        return {"total": len(rows), "plans": [dict(r) for r in rows]}
    finally:
        connection.close()


@app.get("/subscriptions/me/context", dependencies=[Depends(get_current_user)])
def get_my_subscription_context(current_user: dict = Depends(get_current_user)):
    """اطلاعات اشتراک فقط برای شرکت یا جایگاه‌های متعلق به کاربر جاری."""
    connection = get_connection()
    try:
        refresh_subscription_statuses(connection)
        if current_user.get("is_platform_admin"):
            connection.commit()
            return {"accounts": [], "subscriptions": [], "invoices": [], "message": "مدیر کل باید از بخش مدیریت اشتراک استفاده کند."}
        accounts = []
        if current_user["role"] == "service_manager" and current_user.get("service_company_id"):
            row = connection.execute("SELECT id, company_name AS name FROM service_companies WHERE id = ?", (current_user["service_company_id"],)).fetchone()
            if row:
                accounts.append({"account_type": "service_company", "account_id": str(row["id"]), "name": row["name"]})
        elif current_user["role"] == "station_manager":
            rows = connection.execute("""
                SELECT s.station_id AS account_id, s.station_name AS name
                FROM stations s JOIN user_stations us ON us.station_id = s.station_id
                WHERE us.user_id = ? ORDER BY s.station_name
            """, (current_user["id"],)).fetchall()
            accounts = [{"account_type": "station", **dict(r)} for r in rows]
        else:
            raise HTTPException(status_code=403, detail="مدیریت اشتراک برای این نقش فعال نیست.")
        # Reuse the same server-side scoping rules as the regular list endpoints.
        subs = []
        invoices = []
        for account in accounts:
            rows = connection.execute("""
                SELECT s.*, p.name AS plan_name, p.billing_cycle, p.price_amount, p.currency, p.tier_code, p.station_limit
                FROM subscriptions s JOIN subscription_plans p ON p.id = s.plan_id
                WHERE s.account_type = ? AND s.account_id = ? ORDER BY s.id DESC
            """, (account["account_type"], account["account_id"])).fetchall()
            subs.extend(dict(r) for r in rows)
            inv = connection.execute("""
                SELECT i.*, p.name AS plan_name FROM invoices i
                JOIN subscriptions s ON s.id = i.subscription_id
                JOIN subscription_plans p ON p.id = s.plan_id
                WHERE s.account_type = ? AND s.account_id = ? ORDER BY i.id DESC
            """, (account["account_type"], account["account_id"])).fetchall()
            invoices.extend(dict(r) for r in inv)
        plan_types = sorted({a["account_type"] for a in accounts})
        plans = []
        if plan_types:
            marks = ",".join("?" for _ in plan_types)
            plans = [dict(r) for r in connection.execute(
                f"SELECT * FROM subscription_plans WHERE is_active = 1 AND account_type IN ({marks}) ORDER BY price_amount",
                plan_types).fetchall()]
        connection.commit()
        return {"accounts": accounts, "subscriptions": subs, "invoices": invoices, "plans": plans}
    finally:
        connection.close()


@app.get("/subscription/plans", dependencies=[Depends(get_current_user)])
def list_subscription_plans(current_user: dict = Depends(get_current_user)):
    connection = get_connection()
    try:
        query = "SELECT * FROM subscription_plans"
        params = []
        if not current_user.get("is_platform_admin"):
            query += " WHERE is_active = 1"
            account_types = ["station"]
            if current_user["role"] in ("service_manager", "technician"):
                account_types.append("service_company")
            query += " AND account_type IN (" + ",".join("?" for _ in account_types) + ")"
            params.extend(account_types)
        query += " ORDER BY account_type, billing_cycle, price_amount"
        rows = connection.execute(query, params).fetchall()
        return {"total": len(rows), "plans": [dict(r) for r in rows]}
    finally:
        connection.close()


@app.post("/subscription/plans", status_code=201, dependencies=[Depends(require_roles("service_manager"))])
def create_subscription_plan(data: SubscriptionPlanCreate, current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user)
    if data.tier_code == "free" and data.price_amount != 0:
        raise HTTPException(status_code=422, detail="طرح رایگان باید مبلغ صفر داشته باشد.")
    connection = get_connection()
    try:
        cursor = connection.execute("""
            INSERT INTO subscription_plans
            (name, account_type, billing_cycle, duration_days, price_amount, currency, description, is_active, tier_code, station_limit)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (data.name.strip(), data.account_type, data.billing_cycle, data.duration_days,
              data.price_amount, data.currency.upper(), data.description, int(data.is_active), data.tier_code, data.station_limit))
        connection.commit()
        return {"message": "پلن اشتراک ایجاد شد.", "plan_id": cursor.lastrowid}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.put("/subscription/plans/{plan_id}", dependencies=[Depends(require_roles("service_manager"))])
def update_subscription_plan(plan_id: int, data: SubscriptionPlanUpdate, current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user)
    fields = data.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(status_code=400, detail="حداقل یک فیلد برای ویرایش لازم است.")
    allowed = {"name", "duration_days", "price_amount", "description", "is_active", "tier_code", "station_limit"}
    if set(fields) - allowed:
        raise HTTPException(status_code=400, detail="فیلد نامعتبر است.")
    connection = get_connection()
    try:
        exists = connection.execute("SELECT id, tier_code, price_amount FROM subscription_plans WHERE id = ?", (plan_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="پلن پیدا نشد.")
        resulting_tier = fields.get("tier_code", exists["tier_code"] or "free")
        resulting_price = fields.get("price_amount", exists["price_amount"])
        if resulting_tier == "free" and int(resulting_price) != 0:
            raise HTTPException(status_code=422, detail="طرح رایگان باید مبلغ صفر داشته باشد.")
        assignments = ", ".join(f"{key} = ?" for key in fields)
        values = [int(v) if key == "is_active" else v for key, v in fields.items()]
        connection.execute(f"UPDATE subscription_plans SET {assignments} WHERE id = ?", (*values, plan_id))
        connection.commit()
        return {"message": "پلن اشتراک به‌روزرسانی شد."}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.get("/admin/subscriptions/accounts", dependencies=[Depends(get_current_user)])
def admin_subscription_accounts(current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user)
    connection = get_connection()
    try:
        stations = [dict(r) for r in connection.execute(
            "SELECT station_id AS account_id, station_name AS name FROM stations ORDER BY station_name"
        ).fetchall()]
        companies = [dict(r) for r in connection.execute(
            "SELECT CAST(id AS TEXT) AS account_id, company_name AS name FROM service_companies ORDER BY company_name"
        ).fetchall()]
        return {"stations": stations, "service_companies": companies}
    finally:
        connection.close()


@app.post("/admin/subscription-codes", status_code=201, dependencies=[Depends(get_current_user)])
def admin_create_subscription_code(data: SubscriptionCodeCreate, current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user)
    account_id = str(data.account_id).strip()
    connection = get_connection()
    try:
        if data.account_type == "station":
            account = connection.execute("SELECT station_id FROM stations WHERE station_id=?", (account_id,)).fetchone()
        else:
            account = connection.execute("SELECT id FROM service_companies WHERE id=?", (account_id,)).fetchone()
        if not account:
            raise HTTPException(status_code=404, detail="حساب مقصد پیدا نشد.")
        plan = connection.execute("SELECT * FROM subscription_plans WHERE id=? AND is_active=1", (data.plan_id,)).fetchone()
        if not plan or plan["account_type"] != data.account_type:
            raise HTTPException(status_code=400, detail="طرح فعال با نوع حساب انتخاب‌شده سازگار نیست.")
        # Code is returned once; only its SHA-256 digest is persisted.
        code = "SY-" + secrets.token_hex(10).upper()
        digest = hashlib.sha256(code.encode("utf-8")).hexdigest()
        expires_at = (datetime.now(IRAN_TZ) + timedelta(days=data.expires_in_days)).isoformat(timespec="seconds")
        connection.execute("""
            INSERT INTO subscription_activation_codes
            (code_hash, code_prefix, account_type, account_id, plan_id, expires_at, created_by)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (digest, code[:6], data.account_type, account_id, data.plan_id, expires_at, current_user["id"]))
        connection.commit()
        return {"message": "کد فعال‌سازی ساخته شد. این کد فقط همین بار نمایش داده می‌شود.", "code": code,
                "expires_at": expires_at, "account_type": data.account_type, "account_id": account_id,
                "plan_name": plan["name"], "tier_code": plan["tier_code"]}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.get("/admin/subscription-codes", dependencies=[Depends(get_current_user)])
def admin_list_subscription_codes(current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user)
    connection = get_connection()
    try:
        rows = connection.execute("""
            SELECT c.id, c.code_prefix, c.account_type, c.account_id, c.expires_at, c.is_active,
                   c.redeemed_at, c.created_at, p.name AS plan_name, p.tier_code,
                   CASE WHEN c.account_type='station' THEN st.station_name ELSE sc.company_name END AS account_name
            FROM subscription_activation_codes c
            JOIN subscription_plans p ON p.id=c.plan_id
            LEFT JOIN stations st ON c.account_type='station' AND st.station_id=c.account_id
            LEFT JOIN service_companies sc ON c.account_type='service_company' AND sc.id=CAST(c.account_id AS INTEGER)
            ORDER BY c.id DESC LIMIT 300
        """).fetchall()
        return {"total": len(rows), "codes": [dict(r) for r in rows]}
    finally:
        connection.close()


@app.patch("/admin/subscription-codes/{code_id}/revoke", dependencies=[Depends(get_current_user)])
def admin_revoke_subscription_code(code_id: int, current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user)
    connection = get_connection()
    try:
        cur = connection.execute("UPDATE subscription_activation_codes SET is_active=0 WHERE id=? AND redeemed_at IS NULL AND is_active=1", (code_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="کد فعال و استفاده‌نشده پیدا نشد.")
        connection.commit()
        return {"message": "کد فعال‌سازی باطل شد."}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.post("/subscriptions/redeem-code", status_code=200, dependencies=[Depends(get_current_user)])
def redeem_subscription_code(data: SubscriptionCodeRedeem, current_user: dict = Depends(get_current_user)):
    if current_user.get("is_platform_admin"):
        raise HTTPException(status_code=400, detail="مدیر سامانه نیازی به فعال‌سازی اشتراک ندارد.")
    code = data.code.strip().upper()
    digest = hashlib.sha256(code.encode("utf-8")).hexdigest()
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        record = connection.execute("""
            SELECT c.*, p.name AS plan_name, p.billing_cycle, p.duration_days, p.price_amount,
                   p.currency, p.tier_code
            FROM subscription_activation_codes c
            JOIN subscription_plans p ON p.id=c.plan_id
            WHERE c.code_hash=?
        """, (digest,)).fetchone()
        if not record or not record["is_active"] or record["redeemed_at"]:
            raise HTTPException(status_code=400, detail="کد فعال‌سازی نامعتبر، غیرفعال یا قبلاً استفاده شده است.")
        if datetime.fromisoformat(record["expires_at"]) < datetime.now(IRAN_TZ):
            raise HTTPException(status_code=400, detail="مهلت استفاده از این کد به پایان رسیده است.")
        ensure_subscription_account_access(connection, record["account_type"], record["account_id"], current_user)
        active = connection.execute("""
            SELECT id FROM subscriptions WHERE account_type=? AND account_id=? AND status IN ('ACTIVE','PENDING')
        """, (record["account_type"], record["account_id"])).fetchone()
        if active:
            raise HTTPException(status_code=409, detail="برای این حساب اشتراک فعال یا در انتظار وجود دارد. ابتدا از مدیر سامانه بخواهید آن را تعیین تکلیف کند.")
        start_date = datetime.now(IRAN_TZ).date()
        end_date = plan_end_date(start_date, record)
        cur = connection.execute("""
            INSERT INTO subscriptions(account_type, account_id, plan_id, start_date, end_date, status, notes, created_by)
            VALUES (?, ?, ?, ?, ?, 'ACTIVE', ?, ?)
        """, (record["account_type"], record["account_id"], record["plan_id"], start_date.isoformat(),
              end_date.isoformat(), "فعال‌سازی با کد اختصاصی", current_user["id"]))
        subscription_id = cur.lastrowid
        invoice_id = create_invoice_for_subscription(connection, subscription_id, record, start_date, end_date, "تسویه با کد فعال‌سازی")
        connection.execute("""
            UPDATE invoices SET status='PAID', paid_at=?, payment_method='activation_code',
                notes='تسویه با کد فعال‌سازی اختصاصی' WHERE id=?
        """, (iran_now(), invoice_id))
        connection.execute("""
            UPDATE subscriptions SET status='ACTIVE', start_date=?, end_date=? WHERE id=?
        """, (start_date.isoformat(), end_date.isoformat(), subscription_id))
        connection.execute("""
            UPDATE subscription_activation_codes SET is_active=0, redeemed_at=?, redeemed_by=?, subscription_id=?
            WHERE id=?
        """, (iran_now(), current_user["id"], subscription_id, record["id"]))
        connection.execute("""
            INSERT INTO subscription_history(subscription_id, actor_user_id, event_type, details)
            VALUES (?, ?, 'CODE_REDEEMED', ?)
        """, (subscription_id, current_user["id"], f"فعال‌سازی طرح {record['plan_name']} با کد اختصاصی"))
        connection.commit()
        return {"message": "اشتراک با موفقیت فعال شد.", "subscription_id": subscription_id,
                "plan_name": record["plan_name"], "tier_code": record["tier_code"],
                "start_date": start_date.isoformat(), "end_date": end_date.isoformat()}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.patch("/admin/subscriptions/{subscription_id}/activate", dependencies=[Depends(get_current_user)])
def admin_activate_subscription(subscription_id: int, data: AdminSubscriptionActivation, current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user)
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        sub = connection.execute("""
            SELECT s.*, p.* FROM subscriptions s JOIN subscription_plans p ON p.id=s.plan_id WHERE s.id=?
        """, (subscription_id,)).fetchone()
        if not sub:
            raise HTTPException(status_code=404, detail="اشتراک پیدا نشد.")
        conflict = connection.execute("""
            SELECT id FROM subscriptions WHERE account_type=? AND account_id=? AND status='ACTIVE' AND id<>?
        """, (sub["account_type"], sub["account_id"], subscription_id)).fetchone()
        if conflict:
            raise HTTPException(status_code=409, detail="این حساب اشتراک فعال دیگری دارد؛ ابتدا آن را غیرفعال کنید.")
        try:
            start = datetime.strptime(data.start_date, "%Y-%m-%d").date() if data.start_date else datetime.now(IRAN_TZ).date()
        except ValueError:
            raise HTTPException(status_code=400, detail="تاریخ شروع باید YYYY-MM-DD باشد.")
        end = plan_end_date(start, sub)
        connection.execute("UPDATE subscriptions SET status='ACTIVE', start_date=?, end_date=?, notes=? WHERE id=?",
                           (start.isoformat(), end.isoformat(), data.notes or "فعال‌سازی دستی توسط مدیر سامانه", subscription_id))
        unpaid = connection.execute("SELECT id FROM invoices WHERE subscription_id=? AND status='UNPAID' ORDER BY id DESC LIMIT 1", (subscription_id,)).fetchone()
        if unpaid:
            connection.execute("UPDATE invoices SET status='PAID', paid_at=?, payment_method='admin_manual', notes='فعال‌سازی دستی توسط مدیر سامانه' WHERE id=?",
                               (iran_now(), unpaid["id"]))
        connection.execute("""
            INSERT INTO subscription_history(subscription_id, actor_user_id, event_type, details)
            VALUES (?, ?, 'ADMIN_ACTIVATED', ?)
        """, (subscription_id, current_user["id"], data.notes or "فعال‌سازی دستی توسط مدیر سامانه"))
        connection.commit()
        return {"message": "اشتراک فعال شد.", "start_date": start.isoformat(), "end_date": end.isoformat()}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.patch("/admin/subscriptions/{subscription_id}/deactivate", dependencies=[Depends(get_current_user)])
def admin_deactivate_subscription(subscription_id: int, data: AdminSubscriptionActivation, current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user)
    connection = get_connection()
    try:
        sub = connection.execute("SELECT id, status, account_type, account_id FROM subscriptions WHERE id=?", (subscription_id,)).fetchone()
        if not sub:
            raise HTTPException(status_code=404, detail="اشتراک پیدا نشد.")
        connection.execute("UPDATE subscriptions SET status='CANCELLED', notes=? WHERE id=?",
                           (data.notes or "غیرفعال‌سازی توسط مدیر سامانه", subscription_id))
        connection.execute("UPDATE subscription_activation_codes SET is_active=0 WHERE subscription_id=? OR (account_type=? AND account_id=? AND redeemed_at IS NULL)",
                           (subscription_id, sub["account_type"], sub["account_id"]))
        connection.execute("""
            INSERT INTO subscription_history(subscription_id, actor_user_id, event_type, details)
            VALUES (?, ?, 'ADMIN_DEACTIVATED', ?)
        """, (subscription_id, current_user["id"], data.notes or "غیرفعال‌سازی توسط مدیر سامانه"))
        connection.commit()
        return {"message": "اشتراک غیرفعال شد."}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.post("/subscriptions", status_code=201, dependencies=[Depends(require_roles("service_manager", "station_manager"))])
def create_subscription(data: SubscriptionCreate, current_user: dict = Depends(get_current_user)):
    connection = get_connection()
    try:
        account_id = str(data.account_id).strip()
        ensure_subscription_account_access(connection, data.account_type, account_id, current_user)
        if data.account_type == "service_company":
            account = connection.execute("SELECT id FROM service_companies WHERE id = ? AND is_active = 1", (account_id,)).fetchone()
        else:
            account = connection.execute("SELECT station_id FROM stations WHERE station_id = ?", (account_id,)).fetchone()
        if not account:
            raise HTTPException(status_code=404, detail="حساب یا جایگاه فعال پیدا نشد.")
        plan = connection.execute("SELECT * FROM subscription_plans WHERE id = ? AND is_active = 1", (data.plan_id,)).fetchone()
        if not plan or plan["account_type"] != data.account_type:
            raise HTTPException(status_code=400, detail="پلن انتخاب‌شده با نوع حساب سازگار نیست یا غیرفعال است.")
        existing = connection.execute("""
            SELECT id FROM subscriptions
            WHERE account_type = ? AND account_id = ? AND status IN ('PENDING','ACTIVE')
        """, (data.account_type, account_id)).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="برای این حساب اشتراک فعال یا در انتظار پرداخت وجود دارد.")
        try:
            start_date = datetime.strptime(data.start_date, "%Y-%m-%d").date() if data.start_date else datetime.now(IRAN_TZ).date()
        except ValueError:
            raise HTTPException(status_code=400, detail="تاریخ شروع باید YYYY-MM-DD باشد.")
        end_date = plan_end_date(start_date, plan)
        cursor = connection.execute("""
            INSERT INTO subscriptions
            (account_type, account_id, plan_id, start_date, end_date, status, notes, created_by)
            VALUES (?, ?, ?, ?, ?, 'PENDING', ?, ?)
        """, (data.account_type, account_id, data.plan_id, start_date.isoformat(),
              end_date.isoformat(), data.notes, current_user["id"]))
        subscription_id = cursor.lastrowid
        invoice_id = create_invoice_for_subscription(connection, subscription_id, plan, start_date, end_date, data.notes)
        if data.discount_code:
            discounts.apply(connection, data.discount_code, plan, data.account_type, account_id, invoice_id, current_user["id"])
        create_notification(
            connection, "subscription_created", "اشتراک جدید ثبت شد",
            f"برای حساب {account_id} اشتراک ثبت و صورتحساب صادر شد.",
            "subscription", subscription_id,
            get_subscription_recipient_ids(connection, data.account_type, account_id),
            event_key=f"subscription_created:{subscription_id}"
        )
        connection.execute("""
            INSERT INTO subscription_history(subscription_id, actor_user_id, event_type, details)
            VALUES (?, ?, 'CREATED', ?)
        """, (subscription_id, current_user["id"], "ایجاد اشتراک و صدور صورتحساب"))
        connection.commit()
        return {"message": "اشتراک ثبت شد.", "subscription_id": subscription_id, "invoice_id": invoice_id,
                "status": "ACTIVE" if (plan["tier_code"] or "free") == "free" else "PENDING",
                "start_date": start_date.isoformat(), "end_date": end_date.isoformat()}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.get("/subscriptions", dependencies=[Depends(get_current_user)])
def list_subscriptions(current_user: dict = Depends(get_current_user)):
    connection = get_connection()
    try:
        refresh_subscription_statuses(connection)
        query = """
            SELECT s.*, p.name AS plan_name, p.billing_cycle, p.price_amount, p.currency, p.tier_code, p.station_limit,
                   CASE WHEN s.account_type = 'service_company' THEN sc.company_name
                        ELSE st.station_name END AS account_name
            FROM subscriptions s
            JOIN subscription_plans p ON p.id = s.plan_id
            LEFT JOIN service_companies sc ON s.account_type = 'service_company' AND sc.id = CAST(s.account_id AS INTEGER)
            LEFT JOIN stations st ON s.account_type = 'station' AND st.station_id = s.account_id
        """
        params = []
        if not current_user.get("is_platform_admin"):
            if current_user["role"] in ("service_manager", "technician"):
                query += " WHERE (s.account_type = 'service_company' AND s.account_id = ?)"
                params.append(str(current_user.get("service_company_id")))
            elif current_user["role"] in ("station_manager", "station_operator"):
                query += """ WHERE s.account_type = 'station'
                    AND s.account_id IN (SELECT station_id FROM user_stations WHERE user_id = ?)"""
                params.append(current_user["id"])
            else:
                query += " WHERE 1 = 0"
        query += " ORDER BY s.id DESC"
        rows = connection.execute(query, params).fetchall()
        connection.commit()
        return {"total": len(rows), "subscriptions": [dict(r) for r in rows]}
    finally:
        connection.close()


@app.post("/subscriptions/{subscription_id}/renew", status_code=201, dependencies=[Depends(require_roles("service_manager", "station_manager"))])
def renew_subscription(subscription_id: int, data: SubscriptionRenew, current_user: dict = Depends(get_current_user)):
    connection = get_connection()
    try:
        subscription = connection.execute("SELECT * FROM subscriptions WHERE id = ?", (subscription_id,)).fetchone()
        if not subscription or subscription["status"] == "CANCELLED":
            raise HTTPException(status_code=404, detail="اشتراک قابل تمدید پیدا نشد.")
        ensure_subscription_account_access(connection, subscription["account_type"], subscription["account_id"], current_user)
        plan_id = data.plan_id or subscription["plan_id"]
        plan = connection.execute("SELECT * FROM subscription_plans WHERE id = ? AND is_active = 1", (plan_id,)).fetchone()
        if not plan or plan["account_type"] != subscription["account_type"]:
            raise HTTPException(status_code=400, detail="پلن تمدید با نوع حساب سازگار نیست.")
        pending_invoice = connection.execute("""
            SELECT id FROM invoices WHERE subscription_id = ? AND status = 'UNPAID'
              AND coverage_start_date IS NOT NULL LIMIT 1
        """, (subscription_id,)).fetchone()
        if pending_invoice:
            raise HTTPException(status_code=409, detail="برای این اشتراک صورتحساب پرداخت‌نشده وجود دارد.")
        today = datetime.now(IRAN_TZ).date()
        current_end = datetime.strptime(subscription["end_date"], "%Y-%m-%d").date()
        start_date = max(today, current_end + timedelta(days=1))
        if data.start_date:
            try:
                requested = datetime.strptime(data.start_date, "%Y-%m-%d").date()
            except ValueError:
                raise HTTPException(status_code=400, detail="تاریخ شروع باید YYYY-MM-DD باشد.")
            start_date = max(requested, today, current_end + timedelta(days=1))
        end_date = plan_end_date(start_date, plan)
        connection.execute("UPDATE subscriptions SET plan_id = ? WHERE id = ?", (plan_id, subscription_id))
        invoice_id = create_invoice_for_subscription(connection, subscription_id, plan, start_date, end_date, data.notes or "تمدید اشتراک")
        connection.execute("""
            INSERT INTO subscription_history(subscription_id, actor_user_id, event_type, details)
            VALUES (?, ?, 'RENEWAL_INVOICED', ?)
        """, (subscription_id, current_user["id"], f"صدور صورتحساب تمدید برای بازه {start_date} تا {end_date}"))
        connection.commit()
        return {"message": "صورتحساب تمدید صادر شد.", "invoice_id": invoice_id,
                "coverage_start_date": start_date.isoformat(), "coverage_end_date": end_date.isoformat()}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.patch("/subscriptions/{subscription_id}/cancel", dependencies=[Depends(require_roles("service_manager"))])
def cancel_subscription(subscription_id: int, data: FaultDecision, current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user)
    connection = get_connection()
    try:
        subscription = connection.execute("SELECT id, status FROM subscriptions WHERE id = ?", (subscription_id,)).fetchone()
        if not subscription:
            raise HTTPException(status_code=404, detail="اشتراک پیدا نشد.")
        if subscription["status"] == "CANCELLED":
            raise HTTPException(status_code=409, detail="اشتراک قبلاً لغو شده است.")
        connection.execute("UPDATE subscriptions SET status = 'CANCELLED' WHERE id = ?", (subscription_id,))
        connection.execute("""
            INSERT INTO subscription_history(subscription_id, actor_user_id, event_type, details)
            VALUES (?, ?, 'CANCELLED', ?)
        """, (subscription_id, current_user["id"], data.reason))
        connection.execute("UPDATE invoices SET status = 'VOID' WHERE subscription_id = ? AND status = 'UNPAID'", (subscription_id,))
        account = connection.execute("SELECT account_type, account_id FROM subscriptions WHERE id = ?", (subscription_id,)).fetchone()
        create_notification(
            connection, "subscription_cancelled", "اشتراک لغو شد",
            f"اشتراک شماره {subscription_id} لغو شد. دلیل: {data.reason or 'ثبت نشده'}",
            "subscription", subscription_id,
            get_subscription_recipient_ids(connection, account["account_type"], account["account_id"]),
            event_key=f"subscription_cancelled:{subscription_id}"
        )
        connection.commit()
        return {"message": "اشتراک لغو شد."}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()



@app.get("/subscriptions/{subscription_id}/history", dependencies=[Depends(get_current_user)])
def get_subscription_history(subscription_id: int, current_user: dict = Depends(get_current_user)):
    connection = get_connection()
    try:
        subscription = connection.execute("""
            SELECT account_type, account_id FROM subscriptions WHERE id = ?
        """, (subscription_id,)).fetchone()
        if not subscription:
            raise HTTPException(status_code=404, detail="اشتراک پیدا نشد.")
        ensure_subscription_account_access(connection, subscription["account_type"], subscription["account_id"], current_user)
        rows = connection.execute("""
            SELECT h.*, u.full_name AS actor_name
            FROM subscription_history h
            LEFT JOIN users u ON u.id = h.actor_user_id
            WHERE h.subscription_id = ?
            ORDER BY h.id DESC
        """, (subscription_id,)).fetchall()
        return {"total": len(rows), "history": [dict(r) for r in rows]}
    finally:
        connection.close()


@app.get("/invoices", dependencies=[Depends(get_current_user)])
def list_invoices(current_user: dict = Depends(get_current_user), status: str | None = None):
    connection = get_connection()
    try:
        query = """
            SELECT i.*, s.account_type, s.account_id, s.status AS subscription_status,
                   CASE WHEN s.account_type = 'service_company' THEN sc.company_name
                        ELSE st.station_name END AS account_name,
                   p.name AS plan_name
            FROM invoices i
            JOIN subscriptions s ON s.id = i.subscription_id
            JOIN subscription_plans p ON p.id = s.plan_id
            LEFT JOIN service_companies sc ON s.account_type = 'service_company' AND sc.id = CAST(s.account_id AS INTEGER)
            LEFT JOIN stations st ON s.account_type = 'station' AND st.station_id = s.account_id
        """
        params = []
        if not current_user.get("is_platform_admin"):
            if current_user["role"] in ("service_manager", "technician"):
                query += " WHERE s.account_type = 'service_company' AND s.account_id = ?"
                params.append(str(current_user.get("service_company_id")))
            elif current_user["role"] in ("station_manager", "station_operator"):
                query += """ WHERE s.account_type = 'station'
                    AND s.account_id IN (SELECT station_id FROM user_stations WHERE user_id = ?)"""
                params.append(current_user["id"])
            else:
                query += " WHERE 1 = 0"
        if status in ("UNPAID", "PAID", "VOID"):
            query += (" AND " if " WHERE " in query else " WHERE ") + "i.status = ?"
            params.append(status)
        query += " ORDER BY i.id DESC"
        rows = connection.execute(query, params).fetchall()
        return {"total": len(rows), "invoices": [dict(r) for r in rows]}
    finally:
        connection.close()


@app.patch("/invoices/{invoice_id}/mark-paid", dependencies=[Depends(require_roles("service_manager"))])
def mark_invoice_paid(invoice_id: int, data: InvoicePaymentUpdate, current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user)
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        invoice = connection.execute("""
            SELECT i.*, s.id AS subscription_id
            FROM invoices i JOIN subscriptions s ON s.id = i.subscription_id
            WHERE i.id = ?
        """, (invoice_id,)).fetchone()
        if not invoice:
            raise HTTPException(status_code=404, detail="صورتحساب پیدا نشد.")
        if invoice["status"] != "UNPAID":
            raise HTTPException(status_code=409, detail="این صورتحساب در وضعیت پرداخت‌نشده نیست.")
        if not invoice["coverage_start_date"] or not invoice["coverage_end_date"]:
            raise HTTPException(status_code=409, detail="بازه پوشش صورتحساب مشخص نیست.")
        connection.execute("""
            UPDATE invoices SET status = 'PAID', paid_at = ?, payment_method = ?,
                payment_reference = ?, notes = COALESCE(?, notes)
            WHERE id = ?
        """, (iran_now(), data.payment_method, data.reference, data.notes, invoice_id))
        conflict = connection.execute("""
            SELECT id FROM subscriptions WHERE account_type=(SELECT account_type FROM subscriptions WHERE id=?)
              AND account_id=(SELECT account_id FROM subscriptions WHERE id=?)
              AND status='ACTIVE' AND id<>?
        """, (invoice["subscription_id"], invoice["subscription_id"], invoice["subscription_id"])).fetchone()
        if conflict:
            raise HTTPException(status_code=409, detail="این حساب در حال حاضر اشتراک فعال دیگری دارد.")
        connection.execute("""
            UPDATE subscriptions SET status = 'ACTIVE', start_date = ?, end_date = ?
            WHERE id = ?
        """, (invoice["coverage_start_date"], invoice["coverage_end_date"], invoice["subscription_id"]))
        connection.execute("""
            INSERT INTO subscription_history(subscription_id, actor_user_id, event_type, details)
            VALUES (?, ?, 'INVOICE_PAID', ?)
        """, (invoice["subscription_id"], current_user["id"], f"پرداخت صورتحساب {invoice['invoice_number']} به روش {data.payment_method}"))
        account = connection.execute("SELECT account_type, account_id FROM subscriptions WHERE id = ?", (invoice["subscription_id"],)).fetchone()
        create_notification(
            connection, "subscription_activated", "اشتراک فعال شد",
            f"پرداخت صورتحساب {invoice['invoice_number']} ثبت شد و اشتراک فعال گردید.",
            "subscription", invoice["subscription_id"],
            get_subscription_recipient_ids(connection, account["account_type"], account["account_id"]),
            event_key=f"subscription_activated:{invoice['subscription_id']}:{invoice['id']}"
        )
        connection.commit()
        return {"message": "پرداخت دستی ثبت شد و اشتراک فعال گردید."}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()



# =========================================================
# پرداخت آنلاین اشتراک با زرین‌پال (Sandbox پیش‌فرض)
# =========================================================

def zarinpal_settings():
    sandbox = os.getenv("ZARINPAL_SANDBOX", "true").strip().lower() in ("1", "true", "yes", "on")
    merchant_id = os.getenv("ZARINPAL_MERCHANT_ID", "").strip()
    if not merchant_id:
        raise HTTPException(status_code=503, detail="شناسه پذیرنده زرین‌پال تنظیم نشده است. مقدار ZARINPAL_MERCHANT_ID را در متغیرهای محیطی وارد کنید.")
    if sandbox:
        base = "https://sandbox.zarinpal.com"
        start_base = "https://sandbox.zarinpal.com/pg/StartPay/"
    else:
        base = "https://payment.zarinpal.com"
        start_base = "https://www.zarinpal.com/pg/StartPay/"
    return merchant_id, base, start_base, sandbox


def zarinpal_post(url: str, payload: dict) -> dict:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as response:
            raw = response.read().decode("utf-8", errors="replace")
            return json.loads(raw or "{}")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        raise HTTPException(status_code=502, detail=f"پاسخ درگاه زرین‌پال ناموفق بود (HTTP {exc.code}): {raw[:500]}")
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=502, detail=f"ارتباط با زرین‌پال برقرار نشد: {str(exc)[:300]}")


def invoice_amount_for_zarinpal(invoice) -> int:
    amount = int(invoice["amount"])
    currency = str(invoice["currency"] or "IRR").upper()
    if currency == "IRR":
        return amount
    if currency == "IRT":
        return amount * 10
    raise HTTPException(status_code=422, detail=f"واحد پول صورتحساب برای زرین‌پال پشتیبانی نمی‌شود: {currency}")


@app.post("/invoices/{invoice_id}/pay", dependencies=[Depends(get_current_user)])
def start_zarinpal_invoice_payment(invoice_id: int, request: Request,
                                   current_user: dict = Depends(get_current_user)):
    merchant_id, base_url, start_base, sandbox = zarinpal_settings()
    connection = get_connection()
    try:
        row = connection.execute("""
            SELECT i.*, s.account_type, s.account_id, s.status AS subscription_status,
                   p.name AS plan_name
            FROM invoices i
            JOIN subscriptions s ON s.id=i.subscription_id
            JOIN subscription_plans p ON p.id=s.plan_id
            WHERE i.id=?
        """, (invoice_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="صورتحساب پیدا نشد.")
        ensure_subscription_account_access(connection, row["account_type"], row["account_id"], current_user)
        if row["status"] != "UNPAID":
            raise HTTPException(status_code=409, detail="این صورتحساب در وضعیت پرداخت‌نشده نیست.")
        if int(row["amount"]) <= 0:
            raise HTTPException(status_code=422, detail="صورتحساب صفر یا رایگان نیازی به پرداخت آنلاین ندارد.")
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute("""
            SELECT authority FROM payment_attempts
            WHERE invoice_id=? AND status='PENDING' AND created_at >= datetime('now','-15 minutes')
            ORDER BY id DESC LIMIT 1
        """, (invoice_id,)).fetchone()
        if existing:
            connection.commit()
            return {"payment_url": start_base + existing["authority"], "authority": existing["authority"],
                    "sandbox": sandbox, "reused": True}
        amount = invoice_amount_for_zarinpal(row)
        public_base = os.getenv("SOOKHTYAR_PUBLIC_BASE_URL", "").strip().rstrip("/")
        if not public_base:
            if not sandbox:
                raise HTTPException(status_code=503, detail="آدرس عمومی سامانه برای پرداخت تنظیم نشده است.")
            public_base = str(request.base_url).rstrip("/")
        callback_url = f"{public_base}/payments/zarinpal/callback"
        payload = {
            "merchant_id": merchant_id,
            "amount": amount,
            "currency": "IRR",
            "callback_url": callback_url,
            "description": f"پرداخت اشتراک سوختینو - فاکتور {row['invoice_number']}",
            "metadata": {"order_id": str(invoice_id)}
        }
        result = zarinpal_post(f"{base_url}/pg/v4/payment/request.json", payload)
        data = result.get("data") or {}
        if data.get("code") != 100 or not data.get("authority"):
            errors = result.get("errors") or {}
            detail = errors.get("message") or data.get("message") or "درگاه درخواست پرداخت را نپذیرفت."
            raise HTTPException(status_code=502, detail=f"خطای زرین‌پال: {detail} (کد {data.get('code', 'نامشخص')})")
        authority = str(data["authority"])
        # تراکنش از قبل باز است تا دو درخواست هم‌زمان authorityهای موازی نسازند.
        fresh = connection.execute("SELECT status FROM invoices WHERE id=?", (invoice_id,)).fetchone()
        if not fresh or fresh["status"] != "UNPAID":
            raise HTTPException(status_code=409, detail="وضعیت صورتحساب تغییر کرده است؛ صفحه را تازه‌سازی کنید.")
        connection.execute("""
            INSERT INTO payment_attempts(invoice_id, provider, authority, amount, status)
            VALUES (?, 'zarinpal', ?, ?, 'PENDING')
        """, (invoice_id, authority, amount))
        connection.commit()
        return {"payment_url": start_base + authority, "authority": authority,
                "sandbox": sandbox, "reused": False}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.get("/payments/zarinpal/callback")
def zarinpal_payment_callback(request: Request):
    authority = request.query_params.get("Authority", "").strip()
    gateway_status = request.query_params.get("Status", "").strip().upper()
    result_page = "/site/panel/subscription.html"
    if not authority:
        return RedirectResponse(f"{result_page}?payment=failed&reason=missing_authority", status_code=303)
    connection = get_connection()
    try:
        attempt = connection.execute("""
            SELECT pa.*, i.status AS invoice_status, i.invoice_number, i.currency,
                   i.subscription_id, i.coverage_start_date, i.coverage_end_date,
                   s.account_type, s.account_id
            FROM payment_attempts pa
            JOIN invoices i ON i.id=pa.invoice_id
            JOIN subscriptions s ON s.id=i.subscription_id
            WHERE pa.authority=? AND pa.provider='zarinpal'
        """, (authority,)).fetchone()
        if not attempt:
            return RedirectResponse(f"{result_page}?payment=failed&reason=unknown_transaction", status_code=303)
        result_page = ("/site/company/subscription.html"
                       if attempt["account_type"] == "service_company"
                       else "/site/panel/subscription.html")
        if attempt["status"] == "PAID" and attempt["invoice_status"] == "PAID":
            return RedirectResponse(f"{result_page}?invoice={attempt['invoice_id']}&payment=success", status_code=303)
        if gateway_status != "OK":
            connection.execute("UPDATE payment_attempts SET status='FAILED', cancelled_at=CURRENT_TIMESTAMP WHERE authority=? AND status='PENDING'", (authority,))
            connection.commit()
            return RedirectResponse(f"{result_page}?invoice={attempt['invoice_id']}&payment=cancelled", status_code=303)

        # پیش از Verify: اگر صورتحساب دیگر قابل پرداخت نیست، وجه نباید برداشت شود.
        if attempt["invoice_status"] != "UNPAID":
            return RedirectResponse(f"{result_page}?invoice={attempt['invoice_id']}&payment=failed&reason=invoice_changed", status_code=303)
        if connection.execute("SELECT 1 FROM subscriptions WHERE account_type=? AND account_id=? AND status='ACTIVE' AND id<>?",
                              (attempt["account_type"], attempt["account_id"], attempt["subscription_id"])).fetchone():
            return RedirectResponse(f"{result_page}?invoice={attempt['invoice_id']}&payment=failed&reason=active_subscription_conflict", status_code=303)

        merchant_id, base_url, _, sandbox = zarinpal_settings()
        verified = zarinpal_post(f"{base_url}/pg/v4/payment/verify.json", {
            "merchant_id": merchant_id,
            "amount": int(attempt["amount"]),
            "authority": authority
        })
        data = verified.get("data") or {}
        verify_code = data.get("code")
        if verify_code not in (100, 101):
            connection.execute("""
                UPDATE payment_attempts SET status='FAILED', raw_response=? WHERE authority=? AND status='PENDING'
            """, (json.dumps(verified, ensure_ascii=False)[:4000], authority))
            connection.commit()
            return RedirectResponse(f"{result_page}?invoice={attempt['invoice_id']}&payment=failed&reason=verification_failed", status_code=303)

        connection.execute("BEGIN IMMEDIATE")
        fresh = connection.execute("""
            SELECT pa.*, i.status AS invoice_status, i.invoice_number, i.subscription_id,
                   i.coverage_start_date, i.coverage_end_date, s.account_type, s.account_id
            FROM payment_attempts pa
            JOIN invoices i ON i.id=pa.invoice_id
            JOIN subscriptions s ON s.id=i.subscription_id
            WHERE pa.authority=?
        """, (authority,)).fetchone()
        if fresh["status"] == "PAID" and fresh["invoice_status"] == "PAID":
            connection.commit()
            return RedirectResponse(f"{result_page}?invoice={attempt['invoice_id']}&payment=success", status_code=303)
        if fresh["invoice_status"] != "UNPAID":
            connection.execute("UPDATE payment_attempts SET status='FAILED' WHERE authority=?", (authority,))
            connection.commit()
            return RedirectResponse(f"{result_page}?invoice={attempt['invoice_id']}&payment=failed&reason=invoice_changed", status_code=303)
        conflict = connection.execute("""
            SELECT id FROM subscriptions WHERE account_type=? AND account_id=?
              AND status='ACTIVE' AND id<>?
        """, (fresh["account_type"], fresh["account_id"], fresh["subscription_id"])).fetchone()
        if conflict:
            connection.execute("UPDATE payment_attempts SET status='FAILED' WHERE authority=?", (authority,))
            connection.commit()
            return RedirectResponse(f"{result_page}?invoice={attempt['invoice_id']}&payment=failed&reason=active_subscription_conflict", status_code=303)

        ref_id = str(data.get("ref_id") or "")
        connection.execute("""
            UPDATE invoices SET status='PAID', paid_at=?, payment_method=CASE WHEN ?=1 THEN 'zarinpal_sandbox' ELSE 'zarinpal' END,
                payment_reference=?, notes=COALESCE(notes, 'پرداخت آنلاین زرین‌پال')
            WHERE id=?
        """, (iran_now(), 1 if sandbox else 0, ref_id, fresh["invoice_id"]))
        connection.execute("""
            UPDATE subscriptions SET status='ACTIVE', start_date=?, end_date=? WHERE id=?
        """, (fresh["coverage_start_date"], fresh["coverage_end_date"], fresh["subscription_id"]))
        connection.execute("""
            UPDATE payment_attempts SET status='PAID', ref_id=?, raw_response=?, verified_at=?
            WHERE authority=?
        """, (ref_id, json.dumps(verified, ensure_ascii=False)[:4000], iran_now(), authority))
        connection.execute("""
            INSERT INTO subscription_history(subscription_id, actor_user_id, event_type, details)
            VALUES (?, NULL, 'ONLINE_PAYMENT_VERIFIED', ?)
        """, (fresh["subscription_id"], f"تأیید پرداخت زرین‌پال؛ فاکتور {fresh['invoice_number']}؛ کد پیگیری {ref_id}"))
        create_notification(
            connection, "subscription_activated", "اشتراک فعال شد",
            f"پرداخت فاکتور {fresh['invoice_number']} با زرین‌پال تأیید شد.",
            "subscription", fresh["subscription_id"],
            get_subscription_recipient_ids(connection, fresh["account_type"], fresh["account_id"]),
            event_key=f"subscription_activated:zarinpal:{fresh['subscription_id']}:{fresh['invoice_id']}"
        )
        connection.commit()
        return RedirectResponse(f"{result_page}?invoice={attempt['invoice_id']}&payment=success", status_code=303)
    except HTTPException:
        connection.rollback()
        return RedirectResponse(f"{result_page}?invoice={attempt['invoice_id']}&payment=failed&reason=gateway_error", status_code=303)
    except Exception:
        connection.rollback()
        return RedirectResponse(f"{result_page}?invoice={attempt['invoice_id']}&payment=failed&reason=internal_error", status_code=303)
    finally:
        connection.close()


@app.post("/auth/register", status_code=201)
def register_public_user(data: PublicUserRegistration):
    """ساخت مستقیم حساب برای چهار نقش؛ بدون صف تأیید مدیر سامانه."""
    full_name = data.full_name.strip()
    username = data.username.strip().translate(FA_DIGITS)
    phone = re.sub(r"\D", "", data.phone.translate(FA_DIGITS))
    company_name = (data.company_name or "").strip()
    station_name = (data.station_name or "").strip()
    national_id = (data.national_id or "").strip() or None
    requested_station_id = (data.station_id or "").strip() or None
    specialties = list(dict.fromkeys(
        item.strip() for item in data.specialties if isinstance(item, str) and item.strip()
    ))

    if not re.fullmatch(r"09\d{9}", phone):
        raise HTTPException(status_code=422, detail="شماره همراه باید ۱۱ رقم و با 09 شروع شود.")
    if (len(data.password) < 8 or not re.search(r"[A-Z]", data.password)
            or not re.search(r"[0-9]", data.password)
            or not re.search(r'[!@#$%^&*(),.?":{}|<>_+=-]', data.password)):
        raise HTTPException(
            status_code=422,
            detail="رمز عبور باید حداقل ۸ نویسه، یک حرف بزرگ انگلیسی، یک عدد و یک کاراکتر خاص داشته باشد."
        )
    if data.role == "service_manager" and len(company_name) < 2:
        raise HTTPException(status_code=422, detail="نام شرکت خدماتی الزامی است.")
    if data.role in ("station_manager", "station_operator") and len(station_name) < 2:
        raise HTTPException(status_code=422, detail="نام جایگاه الزامی است.")
    if data.role == "technician" and not specialties:
        raise HTTPException(status_code=422, detail="برای ثبت‌نام تکنسین، حداقل یک تخصص وارد کنید.")

    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute(
            "SELECT 1 FROM users WHERE username = ? COLLATE NOCASE", (username,)
        ).fetchone():
            raise HTTPException(status_code=409, detail="این نام کاربری قبلاً ثبت شده است.")

        service_company_id = None
        technician_id = None
        linked_station_id = None
        registration_company_name = company_name or None
        registration_station_name = station_name or None

        if data.role == "service_manager":
            service_company_id = connection.execute(
                """INSERT INTO service_companies
                   (company_name, national_id, phone, is_active, created_at)
                   VALUES (?, ?, ?, 1, ?)""",
                (company_name, national_id, phone, iran_now())
            ).lastrowid

        elif data.role == "station_manager":
            station_key = requested_station_id or ("SELF-" + secrets.token_hex(10).upper())
            if connection.execute(
                "SELECT 1 FROM stations WHERE station_id = ?", (station_key,)
            ).fetchone():
                raise HTTPException(status_code=409, detail="این شناسه جایگاه قبلاً در سامانه ثبت شده است.")
            connection.execute(
                """INSERT INTO stations
                   (station_id, station_name, phone, verification_status, source, is_active)
                   VALUES (?, ?, ?, 'SELF_REGISTERED', 'self_registration', 1)""",
                (station_key, station_name, phone)
            )
            linked_station_id = station_key

        elif data.role == "station_operator":
            station_row = None
            if requested_station_id:
                station_row = connection.execute(
                    """SELECT station_id, station_name FROM stations
                       WHERE station_id = ? AND is_active = 1""",
                    (requested_station_id,)
                ).fetchone()
                if station_row and station_row["station_name"].strip().casefold() != station_name.casefold():
                    station_row = None
            else:
                matches = connection.execute(
                    """SELECT station_id, station_name FROM stations
                       WHERE station_name = ? COLLATE NOCASE AND is_active = 1
                       ORDER BY id DESC LIMIT 2""",
                    (station_name,)
                ).fetchall()
                if len(matches) == 1:
                    station_row = matches[0]
            if station_row:
                linked_station_id = station_row["station_id"]

        elif data.role == "technician":
            if company_name:
                company_matches = connection.execute(
                    """SELECT id FROM service_companies
                       WHERE company_name = ? COLLATE NOCASE AND is_active = 1
                       ORDER BY id DESC LIMIT 2""",
                    (company_name,)
                ).fetchall()
                if len(company_matches) == 1:
                    service_company_id = company_matches[0]["id"]
            technician_id = connection.execute(
                """INSERT INTO technicians
                   (full_name, phone, specialty, service_company_id, specialties_json,
                    workplace_station_name, is_active)
                   VALUES (?, ?, ?, ?, ?, ?, 1)""",
                (full_name, phone, "، ".join(specialties), service_company_id,
                 json.dumps(specialties, ensure_ascii=False), station_name or None)
            ).lastrowid

        user_id = connection.execute(
            """INSERT INTO users
               (username, password_hash, full_name, role, technician_id, is_active,
                token_version, created_at, service_company_id, is_platform_admin, phone,
                registration_company_name, registration_station_name)
               VALUES (?, ?, ?, ?, ?, 1, 0, ?, ?, 0, ?, ?, ?)""",
            (username, hash_password(data.password), full_name, data.role, technician_id,
             iran_now(), service_company_id, phone, registration_company_name,
             registration_station_name)
        ).lastrowid

        if linked_station_id:
            connection.execute(
                "INSERT INTO user_stations (user_id, station_id, created_at) VALUES (?, ?, ?)",
                (user_id, linked_station_id, iran_now())
            )

        connection.commit()
        token = create_access_token(user_id, data.role, 0)
        user_payload = {
            "id": user_id,
            "username": username,
            "full_name": full_name,
            "role": data.role,
            "technician_id": technician_id,
            "is_platform_admin": False
        }
        message = "حساب کاربری ساخته شد و اکنون می‌توانید وارد پنل شوید."
        if data.role == "station_operator" and not linked_station_id:
            message += " جایگاه واردشده با اطلاعات موجود تطبیق نداشت؛ حساب ساخته شد اما برای ثبت عملیات باید بعداً به جایگاه متصل شود."
        if data.role == "technician" and not service_company_id and company_name:
            message += " شرکت واردشده پیدا نشد؛ حساب تکنسین بدون اتصال به شرکت ساخته شد."
        return {
            "message": message,
            "access_token": token,
            "token_type": "bearer",
            "user": user_payload
        }
    except HTTPException:
        connection.rollback()
        raise
    except Exception as exc:
        connection.rollback()
        if "UNIQUE constraint failed: users.username" in str(exc):
            raise HTTPException(status_code=409, detail="این نام کاربری قبلاً ثبت شده است.")
        raise
    finally:
        connection.close()


@app.post("/membership-requests", status_code=201)
def create_membership_request(data: MembershipRequestCreate):
    """ثبت درخواست عضویت؛ ایجاد حساب تنها پس از تأیید مدیر کل انجام می‌شود."""
    if data.request_type == "station" and not data.station_id:
        raise HTTPException(status_code=422, detail="شناسه یکتای جایگاه برای درخواست عضویت جایگاه الزامی است.")
    connection = get_connection()
    try:
        if connection.execute("SELECT 1 FROM users WHERE username = ? COLLATE NOCASE", (data.username.strip(),)).fetchone():
            raise HTTPException(status_code=409, detail="این نام کاربری قبلاً ثبت شده است.")
        if data.station_id and connection.execute("SELECT 1 FROM stations WHERE station_id = ?", (data.station_id.strip(),)).fetchone():
            raise HTTPException(status_code=409, detail="شناسه جایگاه از قبل در سامانه وجود دارد.")
        cursor = connection.execute("""
            INSERT INTO membership_requests
              (request_type, organization_name, full_name, username, password_hash, phone,
               station_id, national_id, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', ?)
        """, (data.request_type, data.organization_name.strip(), data.full_name.strip(),
              data.username.strip(), hash_password(data.password), data.phone.strip(),
              data.station_id.strip() if data.station_id else None, data.national_id, iran_now()))
        connection.commit()
        return {"message": "درخواست عضویت با موفقیت ثبت شد و پس از بررسی مدیر سامانه نتیجه اعلام می‌شود.", "request_id": cursor.lastrowid}
    except HTTPException:
        connection.rollback()
        raise
    except Exception as exc:
        connection.rollback()
        if "UNIQUE constraint failed" in str(exc):
            raise HTTPException(status_code=409, detail="درخواست معلقی با این نام کاربری وجود دارد.")
        raise
    finally:
        connection.close()


@app.get("/admin/membership-requests")
def list_membership_requests(status: Literal["PENDING", "APPROVED", "REJECTED"] | None = None,
                             current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user)
    connection = get_connection()
    try:
        query = """SELECT id, request_type, organization_name, full_name, username, phone,
                          station_id, national_id, status, review_note, reviewed_at, created_at
                   FROM membership_requests"""
        params = []
        if status:
            query += " WHERE status = ?"
            params.append(status)
        query += " ORDER BY created_at DESC, id DESC"
        rows = connection.execute(query, params).fetchall()
        return {"total": len(rows), "requests": [dict(row) for row in rows]}
    finally:
        connection.close()


@app.post("/admin/membership-requests/{request_id}/review")
def review_membership_request(request_id: int, decision: MembershipRequestDecision,
                              current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user)
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        request = connection.execute("SELECT * FROM membership_requests WHERE id = ?", (request_id,)).fetchone()
        if not request:
            raise HTTPException(status_code=404, detail="درخواست عضویت پیدا نشد.")
        if request["status"] != "PENDING":
            raise HTTPException(status_code=409, detail="این درخواست قبلاً بررسی شده است.")
        if decision.decision == "reject":
            if not decision.reason or len(decision.reason.strip()) < 3:
                raise HTTPException(status_code=422, detail="برای رد درخواست، ذکر دلیل الزامی است.")
            connection.execute("""UPDATE membership_requests SET status='REJECTED', password_hash='REDACTED', review_note=?,
                                 reviewed_by=?, reviewed_at=? WHERE id=?""",
                               (decision.reason.strip(), current_user["id"], iran_now(), request_id))
            connection.commit()
            return {"message": "درخواست عضویت رد شد.", "request_id": request_id, "status": "REJECTED"}

        if connection.execute("SELECT 1 FROM users WHERE username = ? COLLATE NOCASE", (request["username"],)).fetchone():
            raise HTTPException(status_code=409, detail="نام کاربری این درخواست اکنون توسط حساب دیگری استفاده شده است.")
        if request["request_type"] == "service_company":
            company_id = connection.execute("""INSERT INTO service_companies
                (company_name, national_id, phone, is_active, created_at)
                VALUES (?, ?, ?, 1, ?)""", (request["organization_name"], request["national_id"], request["phone"], iran_now())).lastrowid
            user_id = connection.execute("""INSERT INTO users
                (username, password_hash, full_name, role, technician_id, is_active,
                 token_version, created_at, service_company_id, is_platform_admin)
                VALUES (?, ?, ?, 'service_manager', NULL, 1, 0, ?, ?, 0)""",
                (request["username"], request["password_hash"], request["full_name"], iran_now(), company_id)).lastrowid
            account_id = str(company_id)
        else:
            station_id = request["station_id"]
            if connection.execute("SELECT 1 FROM stations WHERE station_id = ?", (station_id,)).fetchone():
                raise HTTPException(status_code=409, detail="شناسه این جایگاه پس از ثبت درخواست در سامانه ثبت شده است.")
            connection.execute("""INSERT INTO stations
                (station_id, station_name, phone, verification_status, source, is_active)
                VALUES (?, ?, ?, 'VERIFIED', 'membership_request', 1)""",
                (station_id, request["organization_name"], request["phone"]))
            user_id = connection.execute("""INSERT INTO users
                (username, password_hash, full_name, role, technician_id, is_active,
                 token_version, created_at, service_company_id, is_platform_admin)
                VALUES (?, ?, ?, 'station_manager', NULL, 1, 0, ?, NULL, 0)""",
                (request["username"], request["password_hash"], request["full_name"], iran_now())).lastrowid
            connection.execute("INSERT INTO user_stations(user_id, station_id, created_at) VALUES (?, ?, ?)",
                               (user_id, station_id, iran_now()))
            account_id = station_id
        connection.execute("""UPDATE membership_requests SET status='APPROVED', password_hash='REDACTED', review_note=?,
                             reviewed_by=?, reviewed_at=?, created_user_id=?, created_account_id=? WHERE id=?""",
                           (decision.reason, current_user["id"], iran_now(), user_id, account_id, request_id))
        connection.commit()
        return {"message": "درخواست تأیید و حساب کاربری ایجاد شد.", "request_id": request_id,
                "user_id": user_id, "account_id": account_id, "status": "APPROVED"}
    except HTTPException:
        connection.rollback()
        raise
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.get("/admin/overview", dependencies=[Depends(require_roles("service_manager"))])
def get_admin_overview(current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user)
    connection = get_connection()
    try:
        refresh_subscription_statuses(connection)
        result = {
            "companies": connection.execute("SELECT COUNT(*) FROM service_companies").fetchone()[0],
            "stations": connection.execute("SELECT COUNT(*) FROM stations").fetchone()[0],
            "users": connection.execute("SELECT COUNT(*) FROM users").fetchone()[0],
            "active_subscriptions": connection.execute("SELECT COUNT(*) FROM subscriptions WHERE status = 'ACTIVE'").fetchone()[0],
            "pending_subscriptions": connection.execute("SELECT COUNT(*) FROM subscriptions WHERE status = 'PENDING'").fetchone()[0],
            "unpaid_invoices": connection.execute("SELECT COUNT(*) FROM invoices WHERE status = 'UNPAID'").fetchone()[0],
            "paid_invoice_total": connection.execute("SELECT COALESCE(SUM(amount),0) FROM invoices WHERE status = 'PAID'").fetchone()[0],
            "open_faults": connection.execute("SELECT COUNT(*) FROM fault_reports WHERE workflow_status NOT IN ('COMPLETED','REJECTED','CANCELLED')").fetchone()[0],
            "pending_memberships": connection.execute("SELECT COUNT(*) FROM membership_requests WHERE status = 'PENDING'").fetchone()[0]
        }
        connection.commit()
        return result
    finally:
        connection.close()


def ensure_fault_access(connection, fault_id: int, current_user: dict):
    fault = connection.execute(
        "SELECT id, station_id, service_company_id FROM fault_reports WHERE id = ?",
        (fault_id,)
    ).fetchone()
    if fault is None:
        raise HTTPException(status_code=404, detail="Fault report not found")
    role = current_user["role"]
    if role == "service_manager":
        if current_user.get("is_platform_admin") or fault["service_company_id"] == current_user.get("service_company_id"):
            return fault
        raise HTTPException(status_code=404, detail="Fault report not found")
    if role in ("station_manager", "station_operator"):
        if not has_station_access(connection, fault["station_id"], current_user):
            raise HTTPException(status_code=404, detail="Fault report not found")
        return fault
    if role == "technician":
        # تعمیرکار باید بتواند سوابق مأموریت‌های قبلی خودش را نیز مشاهده کند؛
        # عملیات تغییردهنده همچنان جداگانه وجود تخصیص فعال را کنترل می‌کنند.
        assigned = connection.execute("""
            SELECT 1 FROM fault_assignments
            WHERE fault_id = ? AND technician_id = ?
            LIMIT 1
        """, (fault_id, current_user["technician_id"])).fetchone()
        if not assigned:
            raise HTTPException(status_code=404, detail="Fault report not found")
        return fault
    raise HTTPException(status_code=403, detail="Access denied")


def ensure_station_manager_access(connection, station_id: str, current_user: dict):
    if current_user.get("is_platform_admin"):
        return
    if current_user["role"] != "station_manager" or not has_station_access(connection, station_id, current_user):
        raise HTTPException(status_code=404, detail="Station not found")


def specialty_matches(technician_specialty: str | None, equipment_type: str) -> bool:
    if not technician_specialty or not equipment_type:
        return False

    values = [
        normalize_text(x)
        for x in re.split(r"[,،;؛|]", technician_specialty)
        if normalize_text(x)
    ]
    equipment = normalize_text(equipment_type)

    # نام‌های رایج فارسی/انگلیسی تجهیزات برای تطبیق با تخصص‌های ثبت‌شده
    equipment_aliases = {
        "تجهیزات گاز": {"cng", "gas", "تجهیزات cng", "تعمیر تجهیزات cng", "cng maintenance", "cng repair"},
        "نازل سوخت": {"نازل", "nozzle", "nazel", "fuel nozzle"},
        "پمپ سوخت": {"پمپ", "pump", "fuel pump"},
        "تجهیزات برقی": {"برق", "electrical", "electric"},
    }

    targets = {equipment}
    for equipment_name, aliases in equipment_aliases.items():
        normalized_name = normalize_text(equipment_name)
        if equipment == normalized_name or equipment in normalized_name or normalized_name in equipment:
            targets.update(normalize_text(alias) for alias in aliases)

    return any(
        value == target or value in target or target in value
        for value in values
        for target in targets
    )

# =========================================================
# فهرست عمومی جایگاه‌های سوخت استان سمنان
# بدون نیاز به ورود به حساب کاربری
# =========================================================

@app.get("/public/stations")
def get_public_stations():

    connection = get_connection()

    try:
        cursor = connection.execute("""
            SELECT
                station_id,
                station_name,
                city_or_district,
                county,
                address_or_location_code,
                fuel_types,
                phone
            FROM stations
            WHERE is_active = 1
              AND COALESCE(station_id, '') NOT LIKE 'TEST-%'
            ORDER BY county, city_or_district, station_name
        """)

        stations = [dict(row) for row in cursor.fetchall()]

        return {
            "total": len(stations),
            "stations": stations
        }

    finally:
        connection.close()
        
# مشاهده فهرست جایگاه‌های مجاز
@app.get("/stations", dependencies=[Depends(get_current_user)])
def get_stations(
    current_user: dict = Depends(
        require_roles(
            "service_manager",
            "station_manager",
            "station_operator",
            "technician"
        )
    )
):
    connection = get_connection()

    try:
        if current_user.get("is_platform_admin"):
            cursor = connection.execute("""
                SELECT s.*, c.service_company_id, sc.company_name AS service_company_name
                FROM stations s
                LEFT JOIN station_service_contracts c
                  ON c.station_id = s.station_id AND c.status = 'ACTIVE'
                LEFT JOIN service_companies sc ON sc.id = c.service_company_id
                ORDER BY s.station_name
            """)

        elif current_user["role"] == "service_manager":
            if current_user.get("is_platform_admin"):
                cursor = connection.execute("""
                    SELECT s.*, c.service_company_id, sc.company_name AS service_company_name
                    FROM stations s
                    LEFT JOIN station_service_contracts c
                      ON c.station_id = s.station_id AND c.status = 'ACTIVE'
                    LEFT JOIN service_companies sc ON sc.id = c.service_company_id
                    WHERE s.is_active = 1 ORDER BY s.station_name
                """)
            else:
                cursor = connection.execute("""
                    SELECT s.*, c.service_company_id, sc.company_name AS service_company_name
                    FROM stations s
                    JOIN station_service_contracts c
                      ON c.station_id = s.station_id AND c.status = 'ACTIVE'
                    JOIN service_companies sc ON sc.id = c.service_company_id AND sc.is_active = 1
                    WHERE s.is_active = 1 AND c.service_company_id = ?
                    ORDER BY s.station_name
                """, (current_user.get("service_company_id"),))

        elif current_user["role"] in (
            "station_manager",
            "station_operator"
        ):
            cursor = connection.execute("""
                SELECT s.*, c.service_company_id, sc.company_name AS service_company_name
                FROM stations s
                JOIN user_stations us
                    ON us.station_id = s.station_id
                LEFT JOIN station_service_contracts c
                    ON c.station_id = s.station_id AND c.status = 'ACTIVE'
                LEFT JOIN service_companies sc ON sc.id = c.service_company_id
                WHERE us.user_id = ?
                  AND s.is_active = 1
                ORDER BY s.station_name
            """, (current_user["id"],))

        else:
            cursor = connection.execute("""
                SELECT DISTINCT s.*, c.service_company_id, sc.company_name AS service_company_name
                FROM stations s
                LEFT JOIN station_service_contracts c
                    ON c.station_id = s.station_id AND c.status = 'ACTIVE'
                LEFT JOIN service_companies sc ON sc.id = c.service_company_id
                JOIN fault_reports fr
                    ON fr.station_id = s.station_id
                JOIN fault_assignments fa
                    ON fa.fault_id = fr.id
                WHERE fa.technician_id = ?
                  AND fa.ended_at IS NULL
                  AND fr.status != 'COMPLETED'
                  AND s.is_active = 1
                ORDER BY s.station_name
            """, (current_user["technician_id"],))

        stations = [dict(row) for row in cursor.fetchall()]

        return {
            "total": len(stations),
            "stations": stations
        }

    finally:
        connection.close()


# ثبت جایگاه جدید توسط مدیر جایگاه
# جایگاه جدید به‌صورت خودکار به حساب ثبت‌کننده متصل می‌شود.
@app.post("/stations", status_code=201, dependencies=[Depends(get_current_user)])
def create_station(
    station: StationCreate,
    current_user: dict = Depends(
        require_roles("station_manager")
    )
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

        if not current_user.get("is_platform_admin"):
            tier, station_limit = get_user_subscription_tier(connection, current_user)
            existing_count = connection.execute("""
                SELECT COUNT(*) AS n FROM user_stations us
                JOIN stations st ON st.station_id=us.station_id
                WHERE us.user_id=? AND st.is_active=1
            """, (current_user["id"],)).fetchone()["n"]
            if existing_count >= station_limit:
                raise HTTPException(status_code=402, detail=f"محدودیت تعداد جایگاه در طرح {tier} تکمیل شده است. برای افزودن جایگاه بیشتر، اشتراک خود را ارتقا دهید.")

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

        if not current_user.get("is_platform_admin"):
            connection.execute("""
                INSERT INTO user_stations (user_id, station_id)
                VALUES (?, ?)
            """, (current_user["id"], station.station_id))

        connection.commit()

        return {
            "message": "Station created successfully",
            "id": cursor.lastrowid,
            "station_id": station.station_id
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# مشاهده جزئیات جایگاه
@app.get("/stations/{station_id}", dependencies=[Depends(get_current_user)])
def get_station(
    station_id: str,
    current_user: dict = Depends(
        require_roles(
            "service_manager",
            "station_manager",
            "station_operator",
            "technician"
        )
    )
):
    connection = get_connection()

    try:
        if not has_station_access(
            connection,
            station_id,
            current_user
        ):
            raise HTTPException(
                status_code=404,
                detail="Station not found"
            )

        station = connection.execute("""
            SELECT s.*, c.service_company_id, sc.company_name AS service_company_name,
                   c.start_date AS service_contract_start_date
            FROM stations s
            LEFT JOIN station_service_contracts c
              ON c.station_id = s.station_id AND c.status = 'ACTIVE'
            LEFT JOIN service_companies sc ON sc.id = c.service_company_id
            WHERE s.station_id = ?
              AND s.is_active = 1
        """, (station_id,)).fetchone()

        if station is None:
            raise HTTPException(
                status_code=404,
                detail="Station not found"
            )

        return dict(station)

    finally:
        connection.close()


# ویرایش جایگاه - فقط مدیر همان جایگاه
@app.put("/stations/{station_id}", dependencies=[Depends(get_current_user)])
def update_station(
    station_id: str,
    station: StationUpdate,
    current_user: dict = Depends(
        require_roles("station_manager")
    )
):
    connection = get_connection()

    try:
        if not has_station_access(
            connection,
            station_id,
            current_user
        ):
            raise HTTPException(
                status_code=404,
                detail="Station not found"
            )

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


# غیرفعال‌سازی جایگاه - فقط مدیر همان جایگاه
@app.delete("/stations/{station_id}", dependencies=[Depends(get_current_user)])
def deactivate_station(
    station_id: str,
    current_user: dict = Depends(
        require_roles("station_manager")
    )
):
    connection = get_connection()

    try:
        if not has_station_access(
            connection,
            station_id,
            current_user
        ):
            raise HTTPException(
                status_code=404,
                detail="Station not found"
            )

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


# فعال‌سازی مجدد جایگاه - فقط مدیر همان جایگاه
@app.patch("/stations/{station_id}/activate", dependencies=[Depends(get_current_user)])
def activate_station(
    station_id: str,
    current_user: dict = Depends(
        require_roles("station_manager")
    )
):
    connection = get_connection()

    try:
        if not has_station_access(
            connection,
            station_id,
            current_user
        ):
            raise HTTPException(
                status_code=404,
                detail="Station not found"
            )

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


@app.post("/faults", status_code=201, dependencies=[Depends(get_current_user)])
def create_fault(
    report: FaultReport,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", min_length=8, max_length=128),
    current_user: dict = Depends(require_roles("station_operator"))
):
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        request_hash = None
        if idempotency_key:
            request_hash, replay = _idempotency_replay(connection, current_user["id"], "POST:/faults", idempotency_key, report.model_dump() if hasattr(report, "model_dump") else report.dict())
            if replay is not None:
                connection.commit()
                replay_body, replay_status = replay
                return JSONResponse(content=replay_body, status_code=replay_status)
        station = connection.execute(
            """
            SELECT s.station_id, s.station_name, sc.id AS service_company_id
            FROM stations s
            LEFT JOIN station_service_contracts c
              ON c.station_id = s.station_id AND c.status = 'ACTIVE'
            LEFT JOIN service_companies sc
              ON sc.id = c.service_company_id AND sc.is_active = 1
            WHERE s.station_id = ?
            """,
            (report.station_id,)
        ).fetchone()

        if station is None:
            raise HTTPException(
                status_code=404,
                detail="Station not found"
            )
        if station["service_company_id"] is None:
            raise HTTPException(status_code=409, detail="برای این جایگاه هنوز قرارداد فعال خدماتی ثبت نشده است.")

        if not has_station_access(connection, report.station_id, current_user):
            raise HTTPException(status_code=404, detail="Station not found")

        # محاسبه اولویت در سمت سرور؛ اولویت ارسالی از مرورگر قابل اعتماد نیست.
        priority, priority_reason = determine_fault_priority(report)
        # متن توضیح پیش‌فرض ممکن است عبارت «خطر ایمنی» را در قالب نفی داشته باشد؛
        # فقط پرچم صریح کاربر یا تشخیص مثبت کلیدواژه‌های خطر باید هشدار ایمنی بسازد.
        safety_risk = bool(
            report.is_safety_risk
            or priority_reason.startswith("نشانه احتمالی خطر ایمنی شناسایی شد:")
        )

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
                created_at,
                service_company_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            report.station_id,
            report.equipment_type,
            report.description,
            report.affected_area,
            int(safety_risk),
            priority,
            priority_reason,
            "NEW",
            created_at,
            station["service_company_id"]
        ))

        fault_id = cursor.lastrowid

        connection.execute("""
            INSERT INTO fault_workflow_history (fault_id, actor_user_id, event_type, old_workflow_status, new_workflow_status, reason)
            VALUES (?, ?, 'SUBMITTED_BY_OPERATOR', NULL, 'PENDING_APPROVAL', 'ثبت درخواست توسط اپراتور جایگاه')
        """, (fault_id, current_user["id"]))

        # اطلاع‌رسانی ثبت خرابی به مدیر جایگاه و مدیر شرکت
        create_notification(
            connection=connection,
            notification_type="fault_submitted",
            title="درخواست خرابی جدید",
            message=f"درخواست خرابی جدید برای جایگاه {station['station_name']} ثبت شد و در انتظار بررسی مدیر جایگاه است.",
            related_type="fault",
            related_id=fault_id,
            event_key=f"fault_submitted:{fault_id}"
        )

        # بررسی ریسک ایمنی و ایجاد اعلان
        if safety_risk:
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
                related_id=fault_id,
                event_key=f"urgent_fault:{fault_id}"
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
                related_id=fault_id,
                event_key=f"urgent_fault:{fault_id}"
            )

        response = {
            "message": "Fault report registered successfully",
            "fault_id": fault_id,
            "status": "NEW",
            "priority": priority,
            "priority_reason": priority_reason,
            "is_safety_risk": safety_risk,
            "created_at": created_at
        }
        if idempotency_key:
            _idempotency_save(connection, current_user["id"], "POST:/faults", idempotency_key, request_hash, response, 201)
        connection.commit()
        return response

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()





@app.get("/faults", dependencies=[Depends(get_current_user)])
def get_faults(current_user: dict = Depends(get_current_user)):

    connection = get_connection()
    try:
        cursor = connection.execute("""
            SELECT
                fr.*, s.station_name, s.city_or_district,
                t.id AS technician_id, t.full_name AS technician_name,
                fa.technician_id AS assigned_technician_id,
                fa.assigned_at AS technician_assigned_at,
                (SELECT t2.full_name FROM fault_assignments a2 JOIN technicians t2 ON t2.id = a2.technician_id
                 WHERE a2.fault_id = fr.id ORDER BY a2.id DESC LIMIT 1) AS last_technician_name
            FROM fault_reports AS fr
            LEFT JOIN stations AS s ON fr.station_id = s.station_id
            LEFT JOIN fault_assignments AS fa
                ON fr.id = fa.fault_id AND fa.ended_at IS NULL
            LEFT JOIN technicians AS t ON fa.technician_id = t.id
            ORDER BY fr.id DESC
        """)

        all_faults = [dict(row) for row in cursor.fetchall()]
        role = current_user["role"]
        if role == "service_manager":
            if current_user.get("is_platform_admin"):
                faults = all_faults
            else:
                faults = [
                    f for f in all_faults
                    if f.get("service_company_id") == current_user.get("service_company_id")
                ]
        elif role in ("station_manager", "station_operator"):
            allowed = {r["station_id"] for r in connection.execute(
                "SELECT station_id FROM user_stations WHERE user_id = ?",
                (current_user["id"],)
            ).fetchall()}
            faults = [f for f in all_faults if f["station_id"] in allowed]
            if role == "station_operator":
                for fault_item in faults:
                    fault_item["technician_id"] = None
                    fault_item["technician_name"] = None
                    fault_item["assigned_technician_id"] = None
        else:
            tech = connection.execute(
                "SELECT specialty, service_company_id FROM technicians WHERE id = ?",
                (current_user["technician_id"],)
            ).fetchone()
            specialty = tech["specialty"] if tech else None
            technician_company_id = tech["service_company_id"] if tech else None
            declined_ids = {row["fault_id"] for row in connection.execute("""
                SELECT DISTINCT fault_id FROM fault_workflow_history
                WHERE actor_user_id = ? AND event_type IN ('TECHNICIAN_UNABLE', 'TECHNICIAN_DECLINED')
            """, (current_user["id"],)).fetchall()}
            historical_ids = {row["fault_id"] for row in connection.execute("""
                SELECT DISTINCT fault_id FROM fault_assignments WHERE technician_id = ?
            """, (current_user["technician_id"],)).fetchall()}
            faults = []
            for f in all_faults:
                if f.get("service_company_id") != technician_company_id:
                    continue
                is_assigned = f["assigned_technician_id"] == current_user["technician_id"]
                is_historical = f["id"] in historical_ids
                is_open_match = (f.get("workflow_status") == "PUBLISHED" and f["assigned_technician_id"] is None and f["id"] not in declined_ids)
                if is_assigned or is_historical or is_open_match:
                    # مأموریت‌های خاتمه‌یافته نیز در سوابق همان تعمیرکار باقی بمانند.
                    if is_historical and not is_assigned:
                        f["technician_id"] = current_user["technician_id"]
                    faults.append(f)

        return {
            "total": len(faults),
            "faults": faults
        }

    finally:
        connection.close()




@app.patch("/faults/{fault_id}/status", dependencies=[Depends(get_current_user)])
def update_fault_status(
    fault_id: int,
    update: FaultStatusUpdate,
    current_user: dict = Depends(require_roles("technician"))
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

        ensure_fault_access(connection, fault_id, current_user)
        # تعمیرکار قبلی فقط حق مشاهده دارد؛ تغییر وضعیت نیازمند تخصیص فعال است.
        if not connection.execute(
            "SELECT 1 FROM fault_assignments WHERE fault_id = ? AND technician_id = ? AND ended_at IS NULL",
            (fault_id, current_user["technician_id"])
        ).fetchone():
            raise HTTPException(status_code=403, detail="این مأموریت دیگر به شما اختصاص ندارد.")
        if update.status != "IN_PROGRESS":
            raise HTTPException(status_code=403, detail="Only the station manager can confirm final completion")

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

        status_history_cursor = connection.execute("""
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
            related_id=fault_id,
            event_key=f"fault_status_changed:{status_history_cursor.lastrowid}"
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



@app.get("/faults/{fault_id}/history", dependencies=[Depends(get_current_user)])
def get_fault_history(fault_id: int, current_user: dict = Depends(get_current_user)):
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
        if current_user["role"] == "technician":
            historical_assignment = connection.execute("""
                SELECT 1 FROM fault_assignments
                WHERE fault_id = ? AND technician_id = ? LIMIT 1
            """, (fault_id, current_user.get("technician_id"))).fetchone()
            if not historical_assignment:
                raise HTTPException(status_code=404, detail="Fault report not found")
        else:
            ensure_fault_access(connection, fault_id, current_user)

        history = connection.execute("""
            SELECT id, fault_id, old_status, new_status, changed_at
            FROM fault_status_history WHERE fault_id = ? ORDER BY id ASC
        """, (fault_id,)).fetchall()
        workflow_history = connection.execute("""
            SELECT h.id, h.event_type, h.old_workflow_status, h.new_workflow_status,
                   h.reason, h.created_at, u.full_name AS actor_name
            FROM fault_workflow_history h
            LEFT JOIN users u ON u.id = h.actor_user_id
            WHERE h.fault_id = ? ORDER BY h.id ASC
        """, (fault_id,)).fetchall()
        workflow_history_data = [dict(row) for row in workflow_history]
        if current_user["role"] == "station_operator":
            for event in workflow_history_data:
                event["actor_name"] = None
        technician_scope = current_user["role"] == "technician"
        assignments = connection.execute("""
            SELECT fa.id, fa.technician_id, t.full_name AS technician_name,
                   fa.assigned_at, fa.ended_at, fa.notes
            FROM fault_assignments fa JOIN technicians t ON t.id=fa.technician_id
            WHERE fa.fault_id=? AND (?=0 OR fa.technician_id=?) ORDER BY fa.id ASC
        """, (fault_id, int(technician_scope), current_user.get("technician_id"))).fetchall()
        actions = connection.execute("""
            SELECT ra.id, ra.technician_id, t.full_name AS technician_name,
                   ra.action_description, ra.notes, ra.performed_at
            FROM repair_actions ra JOIN technicians t ON t.id=ra.technician_id
            WHERE ra.fault_id=? AND (?=0 OR ra.technician_id=?) ORDER BY ra.id ASC
        """, (fault_id, int(technician_scope), current_user.get("technician_id"))).fetchall()
        related_notifications = connection.execute("""
            SELECT n.id, n.notification_type, n.title, n.message, n.created_at
            FROM notifications n WHERE n.related_type='fault' AND n.related_id=?
              AND (?=0 OR EXISTS (SELECT 1 FROM notification_recipients nr WHERE nr.notification_id=n.id AND nr.user_id=?))
            ORDER BY n.id ASC
        """, (fault_id, int(technician_scope), current_user["id"])).fetchall()

        timeline = []
        for event in workflow_history_data:
            timeline.append({"type": "workflow", "event": event["event_type"], "title": event["event_type"],
                             "details": event.get("reason"), "actor_name": event.get("actor_name"), "created_at": event.get("created_at")})
        for item in assignments:
            timeline.append({"type": "assignment", "event": "ASSIGNED", "title": "تخصیص تعمیرکار",
                             "details": item["technician_name"], "actor_name": None, "created_at": item["assigned_at"]})
            if item["ended_at"]:
                timeline.append({"type": "assignment_ended", "event": "ASSIGNMENT_ENDED", "title": "پایان تخصیص تعمیرکار",
                                 "details": item["technician_name"], "actor_name": None, "created_at": item["ended_at"]})
        for item in actions:
            timeline.append({"type": "repair_action", "event": "REPAIR_ACTION", "title": "اقدام تعمیراتی",
                             "details": item["action_description"], "actor_name": item["technician_name"], "created_at": item["performed_at"]})
        for item in related_notifications:
            timeline.append({"type": "notification", "event": item["notification_type"], "title": item["title"],
                             "details": item["message"], "actor_name": None, "created_at": item["created_at"]})
        timeline.sort(key=lambda item: item.get("created_at") or "")
        return {
            "fault_id": fault_id,
            "history": [dict(row) for row in history],
            "workflow_history": workflow_history_data,
            "assignments": [dict(row) for row in assignments],
            "repair_actions": [dict(row) for row in actions],
            "related_notifications": [dict(row) for row in related_notifications],
            "timeline": timeline
        }

    finally:
        connection.close()




# =========================================================
# مدیریت رمزها، اپراتورها و دارایی‌های جایگاه
# =========================================================
def _manager_station_ids(connection, user_id):
    return [r['station_id'] for r in connection.execute('SELECT station_id FROM user_stations WHERE user_id=?', (user_id,)).fetchall()]

@app.post('/technicians/{technician_id}/reset-password', dependencies=[Depends(require_subscription_feature("technician_management")), Depends(get_current_user)])
def reset_technician_password(technician_id: int, data: AdminPasswordReset, current_user: dict = Depends(require_roles('service_manager'))):
    con=get_connection()
    try:
        row=con.execute("SELECT u.id FROM users u JOIN technicians t ON t.id=u.technician_id WHERE t.id=? AND u.role='technician' AND (?=1 OR t.service_company_id=?)",(technician_id,int(bool(current_user.get('is_platform_admin'))),current_user.get('service_company_id'))).fetchone()
        if not row: raise HTTPException(404,'حساب ورود این تعمیرکار در محدوده شرکت شما پیدا نشد.')
        con.execute('UPDATE users SET password_hash=?, token_version=token_version+1 WHERE id=?',(hash_password(data.new_password),row['id']))
        con.commit(); return {'message':'رمز تکنسین بازنشانی شد و نشست‌های قبلی باطل شدند.'}
    finally: con.close()


@app.get("/station-monitoring-status", dependencies=[Depends(require_subscription_feature("monitoring")), Depends(get_current_user)])
def get_station_monitoring_status(station_id: str | None = None, current_user: dict = Depends(require_roles("station_manager"))):
    """
    وضعیت مانیتورینگ از تجهیزات تعریف‌شده و خرابی‌های تأییدشده استخراج می‌شود.
    خرابی فقط وقتی روی تجهیز اثر می‌گذارد که affected_area دقیقاً با نام یا کد همان تجهیز منطبق باشد.
    درخواست‌های در انتظار تأیید یا ردشده هیچ تغییری در وضعیت تجهیز ایجاد نمی‌کنند.
    """
    connection = get_connection()
    try:
        allowed_ids = _manager_station_ids(connection, current_user["id"])
        if not allowed_ids:
            return {"station_id": None, "assets": [], "healthy_count": 0, "faulty_count": 0}
        target_id = station_id or allowed_ids[0]
        if target_id not in allowed_ids:
            raise HTTPException(status_code=403, detail="دسترسی به این جایگاه مجاز نیست.")

        def normalize_asset_key(value):
            value = str(value or "").strip()
            return value.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")).casefold()

        assets = connection.execute(
            "SELECT id, station_id, asset_type, name, code, quantity, status, notes FROM station_assets WHERE station_id=? ORDER BY asset_type, id",
            (target_id,)
        ).fetchall()
        faults = connection.execute("""
            SELECT id, equipment_type, description, affected_area, priority, workflow_status, status, created_at
            FROM fault_reports
            WHERE station_id=?
              AND workflow_status IN ('PUBLISHED','IN_PROGRESS','WAITING_CONFIRMATION','REASSIGNMENT_REQUESTED')
            ORDER BY id DESC
        """, (target_id,)).fetchall()

        result = []
        for row in assets:
            asset = dict(row)
            keys = {normalize_asset_key(asset.get("name")), normalize_asset_key(asset.get("code"))}
            keys.discard("")
            linked = next((dict(f) for f in faults if normalize_asset_key(f["affected_area"]) in keys), None)
            if linked:
                wf = linked.get("workflow_status")
                if wf == "PUBLISHED":
                    label, state = "نیازمند تعمیر", "FAULTY"
                elif wf == "WAITING_CONFIRMATION":
                    label, state = "در انتظار تأیید تعمیر", "FAULTY"
                else:
                    label, state = "در حال تعمیر", "FAULTY"
                asset.update({
                    "monitoring_status": state,
                    "status_label": label,
                    "fault_type": linked.get("equipment_type"),
                    "fault_id": linked.get("id"),
                    "fault_priority": linked.get("priority"),
                })
            else:
                is_active = str(asset.get("status") or "ACTIVE").upper() in ("ACTIVE", "HEALTHY", "OK")
                asset.update({
                    "monitoring_status": "HEALTHY" if is_active else "INACTIVE",
                    "status_label": "سالم" if is_active else "غیرفعال",
                    "fault_type": None,
                    "fault_id": None,
                    "fault_priority": None,
                })
            result.append(asset)

        return {
            "station_id": target_id,
            "assets": result,
            "healthy_count": sum(1 for item in result if item["monitoring_status"] == "HEALTHY"),
            "faulty_count": sum(1 for item in result if item["monitoring_status"] == "FAULTY"),
        }
    finally:
        connection.close()


@app.get('/company/equipment-options')
def company_equipment_options(station_id: str, current_user: dict = Depends(require_roles('service_manager'))):
    con=get_connection()
    try:
        rows=con.execute("""SELECT DISTINCT a.name FROM station_assets a
            JOIN station_service_contracts c ON c.station_id=a.station_id
            WHERE a.station_id=? AND c.service_company_id=? AND c.status='ACTIVE' ORDER BY a.name""",
            (station_id,current_user.get('service_company_id'))).fetchall()
        return {'items':[r['name'] for r in rows]}
    finally: con.close()


@app.get('/station-assets', dependencies=[Depends(get_current_user)])
def list_station_assets(station_id: str | None = None, current_user: dict = Depends(require_roles('station_manager'))):
    con=get_connection()
    try:
        ids=_manager_station_ids(con,current_user['id'])
        if not ids: return {'assets':[]}
        target=station_id or ids[0]
        if target not in ids: raise HTTPException(403,'دسترسی به این جایگاه مجاز نیست.')
        rows=con.execute('SELECT * FROM station_assets WHERE station_id=? ORDER BY asset_type,id DESC',(target,)).fetchall()
        return {'assets':[dict(r) for r in rows], 'station_id':target}
    finally: con.close()

@app.post('/station-assets', status_code=201, dependencies=[Depends(get_current_user)])
def create_station_asset(data: StationAssetCreate, current_user: dict = Depends(require_roles('station_manager'))):
    con=get_connection()
    try:
        ids=_manager_station_ids(con,current_user['id'])
        if not ids: raise HTTPException(403,'برای حساب شما جایگاهی ثبت نشده است.')
        target = data.station_id or ids[0]
        if target not in ids: raise HTTPException(403,'دسترسی به این جایگاه مجاز نیست.')
        cur=con.execute('INSERT INTO station_assets(station_id,asset_type,name,code,quantity,status,notes,created_by) VALUES(?,?,?,?,?,?,?,?)',(target,data.asset_type,data.name.strip(),data.code,data.quantity,data.status,data.notes,current_user['id']))
        con.commit(); return {'id':cur.lastrowid,'message':'دارایی جایگاه ثبت شد.'}
    finally: con.close()

@app.put('/station-assets/{asset_id}', dependencies=[Depends(get_current_user)])
def update_station_asset(asset_id: int, data: StationAssetCreate, current_user: dict = Depends(require_roles('station_manager'))):
    con=get_connection()
    try:
        ids=_manager_station_ids(con,current_user['id'])
        cur=con.execute('UPDATE station_assets SET asset_type=?,name=?,code=?,quantity=?,status=?,notes=? WHERE id=? AND station_id IN (%s)' % (','.join('?'*len(ids)) or "''"),(data.asset_type,data.name.strip(),data.code,data.quantity,data.status,data.notes,asset_id,*ids))
        if not cur.rowcount: raise HTTPException(404,'دارایی پیدا نشد.')
        con.commit(); return {'message':'اطلاعات دارایی به‌روزرسانی شد.'}
    finally: con.close()

@app.post('/station-operators', status_code=201, dependencies=[Depends(get_current_user)])
def create_station_operator(data: OperatorCreate, current_user: dict = Depends(require_roles('station_manager'))):
    con=get_connection()
    tier,_=get_user_subscription_tier(con,current_user)
    limit={"free":1,"pro":5}.get(tier)
    used=con.execute("SELECT COUNT(DISTINCT u.id) FROM users u JOIN user_stations a ON a.user_id=u.id JOIN user_stations m ON m.station_id=a.station_id WHERE m.user_id=? AND u.role='station_operator' AND u.is_active=1",(current_user['id'],)).fetchone()[0]
    if limit is not None and used>=limit:
        con.close(); raise HTTPException(402,f"سقف اپراتور طرح فعلی شما {limit} نفر است. برای افزودن بیشتر، طرح را ارتقا دهید.")
    try:
        ids=_manager_station_ids(con,current_user['id']); station=data.station_id or (ids[0] if ids else None)
        if not station or station not in ids: raise HTTPException(403,'فقط امکان ثبت اپراتور برای جایگاه تحت مدیریت وجود دارد.')
        if con.execute('SELECT 1 FROM users WHERE username=? COLLATE NOCASE',(data.username.strip(),)).fetchone(): raise HTTPException(409,'نام کاربری تکراری است.')
        cur=con.execute("INSERT INTO users(username,password_hash,full_name,role,is_active,created_at,phone) VALUES(?,?,?,'station_operator',1,?,?)",(data.username.strip(),hash_password(data.password),data.full_name.strip(),iran_now(),data.phone))
        con.execute('INSERT INTO user_stations(user_id,station_id) VALUES(?,?)',(cur.lastrowid,station)); con.commit()
        return {'user_id':cur.lastrowid,'message':'حساب اپراتور ساخته شد.'}
    finally: con.close()

@app.get('/station-operators', dependencies=[Depends(get_current_user)])
def list_station_operators(current_user: dict = Depends(require_roles('station_manager'))):
    con=get_connection()
    try:
        ids=_manager_station_ids(con,current_user['id'])
        if not ids:return {'operators':[]}
        q=','.join('?'*len(ids)); rows=con.execute(f"SELECT u.id,u.username,u.full_name,u.is_active,us.station_id FROM users u JOIN user_stations us ON us.user_id=u.id WHERE u.role='station_operator' AND us.station_id IN ({q}) ORDER BY u.id DESC",ids).fetchall()
        return {'operators':[dict(r) for r in rows]}
    finally: con.close()

@app.post('/station-operators/{user_id}/reset-password', dependencies=[Depends(require_subscription_feature("operator_management")), Depends(get_current_user)])
def reset_operator_password(user_id: int, data: AdminPasswordReset, current_user: dict = Depends(require_roles('station_manager'))):
    con=get_connection()
    try:
        ids=_manager_station_ids(con,current_user['id'])
        if not ids: raise HTTPException(404,'جایگاهی به حساب شما متصل نیست.')
        q=','.join('?'*len(ids)); cur=con.execute(f"UPDATE users SET password_hash=?,token_version=token_version+1 WHERE id=? AND role='station_operator' AND id IN (SELECT user_id FROM user_stations WHERE station_id IN ({q}))",(hash_password(data.new_password),user_id,*ids))
        if not cur.rowcount: raise HTTPException(404,'اپراتور در جایگاه شما پیدا نشد.')
        con.commit(); return {'message':'رمز اپراتور بازنشانی شد.'}
    finally: con.close()


@app.get('/station-technicians', dependencies=[Depends(get_current_user)])
def list_station_technicians(current_user: dict = Depends(require_roles('station_manager'))):
    """تکنسین‌های شرکت خدماتی دارای قرارداد فعال با جایگاه‌های تحت مدیریت."""
    con = get_connection()
    try:
        station_ids = _manager_station_ids(con, current_user['id'])
        if not station_ids:
            return {'technicians': []}
        placeholders = ','.join('?' * len(station_ids))
        rows = con.execute(f"""
            SELECT DISTINCT
                t.id, t.full_name, t.phone, t.specialty, t.specialties_json,
                t.is_active, sc.company_name, s.station_id, s.station_name,
                EXISTS(
                    SELECT 1 FROM users u
                    WHERE u.technician_id=t.id AND u.role='technician' AND u.is_active=1
                ) AS has_active_account
            FROM technicians t
            JOIN station_service_contracts c
              ON c.service_company_id=t.service_company_id AND c.status='ACTIVE'
            JOIN stations s ON s.station_id=c.station_id
            JOIN service_companies sc ON sc.id=t.service_company_id
            WHERE c.station_id IN ({placeholders})
            ORDER BY s.station_name, t.full_name
        """, station_ids).fetchall()
        return {'technicians': [dict(row) for row in rows]}
    finally:
        con.close()


# =========================================================
# مدیریت تعمیرکاران
# =========================================================

# ثبت تعمیرکار - فقط مدیر شرکت خدماتی
@app.post("/technicians", dependencies=[Depends(get_current_user), Depends(require_subscription_feature("technician_management"))])
def create_technician(
    technician: TechnicianCreate,
    current_user: dict = Depends(
        require_roles("service_manager")
    )
):
    connection = get_connection()

    try:
        if bool(technician.username) != bool(technician.password):
            raise HTTPException(status_code=422, detail="برای ساخت حساب ورود تعمیرکار، نام کاربری و رمز عبور هر دو الزامی هستند.")
        if technician.username:
            duplicate = connection.execute("SELECT 1 FROM users WHERE username = ?", (technician.username.strip(),)).fetchone()
            if duplicate:
                raise HTTPException(status_code=409, detail="این نام کاربری قبلاً ثبت شده است.")

        cursor = connection.execute("""
            INSERT INTO technicians (
                full_name, phone, specialty, service_company_id, specialties_json
            ) VALUES (?, ?, ?, ?, ?)
        """, (
            technician.full_name.strip(), technician.phone,
            technician.specialty.strip() if technician.specialty else (', '.join(technician.specialties) or None),
            current_user.get("service_company_id"), json.dumps(list(dict.fromkeys(x.strip() for x in technician.specialties if x.strip())), ensure_ascii=False)
        ))
        technician_id = cursor.lastrowid
        user_id = None
        if technician.username and technician.password:
            user_cursor = connection.execute("""
                INSERT INTO users (
                    username, password_hash, full_name, role, technician_id,
                    is_active, created_at, service_company_id, phone
                ) VALUES (?, ?, ?, 'technician', ?, 1, ?, ?, ?)
            """, (
                technician.username.strip(), hash_password(technician.password),
                technician.full_name.strip(), technician_id, iran_now(),
                current_user.get("service_company_id"), technician.phone
            ))
            user_id = user_cursor.lastrowid

        connection.commit()

        return {
            "message": "Technician created successfully",
            "technician_id": technician_id,
            "user_id": user_id,
            "login_created": user_id is not None
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# مشاهده فهرست تعمیرکاران - فقط مدیر شرکت خدماتی
@app.get("/technicians", dependencies=[Depends(get_current_user), Depends(require_subscription_feature("technician_management"))])
def get_technicians(
    current_user: dict = Depends(
        require_roles("service_manager")
    )
):
    connection = get_connection()

    try:
        if current_user.get("is_platform_admin"):
            technicians = connection.execute("""
                SELECT t.*,
                       EXISTS(SELECT 1 FROM users u WHERE u.technician_id = t.id AND u.role = 'technician' AND u.is_active = 1) AS has_active_account
                FROM technicians t ORDER BY t.id DESC
            """).fetchall()
        else:
            technicians = connection.execute("""
                SELECT t.*,
                       EXISTS(SELECT 1 FROM users u WHERE u.technician_id = t.id AND u.role = 'technician' AND u.is_active = 1) AS has_active_account
                FROM technicians t
                WHERE t.service_company_id = ?
                ORDER BY t.id DESC
            """, (current_user.get("service_company_id"),)).fetchall()

        return [dict(row) for row in technicians]

    finally:
        connection.close()


# مشاهده جزئیات تعمیرکار - فقط مدیر شرکت خدماتی
@app.get("/technicians/{technician_id}", dependencies=[Depends(get_current_user)])
def get_technician(
    technician_id: int,
    current_user: dict = Depends(
        require_roles("service_manager")
    )
):
    connection = get_connection()

    try:
        technician = connection.execute("""
            SELECT *
            FROM technicians
            WHERE id = ?
              AND (? = 1 OR service_company_id = ?)
        """, (technician_id, int(bool(current_user.get("is_platform_admin"))), current_user.get("service_company_id"))).fetchone()

        if technician is None:
            raise HTTPException(
                status_code=404,
                detail="Technician not found"
            )

        return dict(technician)

    finally:
        connection.close()


# ویرایش تعمیرکار - فقط مدیر شرکت خدماتی
@app.put("/technicians/{technician_id}", dependencies=[Depends(get_current_user), Depends(require_subscription_feature("technician_management"))])
def update_technician(
    technician_id: int,
    technician: TechnicianUpdate,
    current_user: dict = Depends(
        require_roles("service_manager")
    )
):
    connection = get_connection()

    try:
        existing = connection.execute("""
            SELECT id
            FROM technicians
            WHERE id = ?
              AND (? = 1 OR service_company_id = ?)
        """, (technician_id, int(bool(current_user.get("is_platform_admin"))), current_user.get("service_company_id"))).fetchone()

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
                specialty = ?, specialties_json = ?
            WHERE id = ?
        """, (
            technician.full_name.strip(),
            technician.phone,
            technician.specialty or (', '.join(technician.specialties) or None),
            json.dumps(list(dict.fromkeys(x.strip() for x in technician.specialties if x.strip())), ensure_ascii=False),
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


# غیرفعال‌سازی تعمیرکار و حساب کاربری مرتبط
@app.patch("/technicians/{technician_id}/deactivate", dependencies=[Depends(require_subscription_feature("technician_management")), Depends(get_current_user)])
def deactivate_technician(
    technician_id: int,
    current_user: dict = Depends(
        require_roles("service_manager")
    )
):
    connection = get_connection()

    try:
        technician = connection.execute("""
            SELECT id, is_active
            FROM technicians
            WHERE id = ?
              AND (? = 1 OR service_company_id = ?)
        """, (technician_id, int(bool(current_user.get("is_platform_admin"))), current_user.get("service_company_id"))).fetchone()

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

        # غیرفعال‌کردن حساب کاربری متصل به تعمیرکار
        connection.execute("""
            UPDATE users
            SET is_active = 0
            WHERE technician_id = ?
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


# فعال‌سازی مجدد تعمیرکار و حساب کاربری مرتبط
@app.patch("/technicians/{technician_id}/activate", dependencies=[Depends(require_subscription_feature("technician_management")), Depends(get_current_user)])
def activate_technician(
    technician_id: int,
    current_user: dict = Depends(
        require_roles("service_manager")
    )
):
    connection = get_connection()

    try:
        technician = connection.execute("""
            SELECT id, is_active
            FROM technicians
            WHERE id = ?
              AND (? = 1 OR service_company_id = ?)
        """, (technician_id, int(bool(current_user.get("is_platform_admin"))), current_user.get("service_company_id"))).fetchone()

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

        # فعال‌کردن حساب کاربری متصل به تعمیرکار
        connection.execute("""
            UPDATE users
            SET is_active = 1
            WHERE technician_id = ?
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


@app.post("/faults/{fault_id}/assign", dependencies=[Depends(get_current_user)])
def assign_technician(
    fault_id: int,
    assignment: FaultAssignmentCreate,
    current_user: dict = Depends(require_roles("service_manager"))
):
    connection = get_connection()

    try:
        connection.execute("BEGIN IMMEDIATE")
        fault = connection.execute("""
            SELECT
                fr.id,
                fr.status,
                fr.workflow_status,
                fr.station_id,
                fr.equipment_type,
                fr.service_company_id,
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

        if (not current_user.get("is_platform_admin")
                and fault["service_company_id"] != current_user.get("service_company_id")):
            raise HTTPException(status_code=404, detail="این درخواست در محدوده شرکت شما نیست.")

        if fault["status"] == "COMPLETED" or fault["workflow_status"] not in ("PUBLISHED", "IN_PROGRESS", "REASSIGNMENT_REQUESTED"):
            raise HTTPException(
                status_code=409,
                detail="فقط مأموریت منتشرشده یا در حال تعمیر قابل ارجاع مجدد است."
            )

        technician = connection.execute("""
            SELECT id, is_active, full_name, specialty, service_company_id
            FROM technicians
            WHERE id = ?
              AND service_company_id = ?
        """, (
            assignment.technician_id,
            fault["service_company_id"]
        )).fetchone()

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

        active_technician_account = connection.execute("""
            SELECT id FROM users
            WHERE technician_id = ?
              AND role = 'technician'
              AND is_active = 1
            LIMIT 1
        """, (assignment.technician_id,)).fetchone()
        if active_technician_account is None:
            raise HTTPException(
                status_code=409,
                detail="برای این تعمیرکار حساب کاربری فعال ثبت نشده است."
            )

        if not specialty_matches(technician["specialty"], fault["equipment_type"]):
            raise HTTPException(
                status_code=400,
                detail="تخصص تعمیرکار با نوع تجهیز این مأموریت مطابقت ندارد."
            )

        active_elsewhere = connection.execute("""
            SELECT fault_id
            FROM fault_assignments
            WHERE technician_id = ?
              AND ended_at IS NULL
              AND fault_id != ?
            LIMIT 1
        """, (assignment.technician_id, fault_id)).fetchone()
        if False and active_elsewhere:  # چند مأموریت هم‌زمان مجاز است
            raise HTTPException(
                status_code=409,
                detail=f"این تعمیرکار در حال حاضر مأموریت فعال شماره {active_elsewhere['fault_id']} را دارد."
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

        old_workflow_status = fault["workflow_status"]
        connection.execute("UPDATE fault_reports SET workflow_status = 'IN_PROGRESS', status = 'IN_PROGRESS' WHERE id = ?", (fault_id,))
        if fault["status"] != "IN_PROGRESS":
            connection.execute("""
                INSERT INTO fault_status_history (fault_id, old_status, new_status, changed_at)
                VALUES (?, ?, 'IN_PROGRESS', ?)
            """, (fault_id, fault["status"], iran_now()))
        connection.execute("""
            INSERT INTO fault_workflow_history (fault_id, actor_user_id, event_type, old_workflow_status, new_workflow_status, reason)
            VALUES (?, ?, 'MANAGER_REASSIGNED', ?, 'IN_PROGRESS', ?)
        """, (fault_id, current_user["id"], old_workflow_status, assignment.notes or "ارجاع مأموریت توسط مدیر شرکت خدماتی"))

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
            related_id=fault_id,
            event_key=f"technician_assigned:{cursor.lastrowid}"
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



@app.get("/faults/{fault_id}/assignments", dependencies=[Depends(require_roles("service_manager", "station_manager", "technician"))])
def get_fault_assignments(fault_id: int, current_user: dict = Depends(get_current_user)):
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
        ensure_fault_access(connection, fault_id, current_user)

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


@app.post("/faults/{fault_id}/actions", dependencies=[Depends(get_current_user)])
def create_repair_action(
    fault_id: int,
    action: RepairActionCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", min_length=8, max_length=128),
    current_user: dict = Depends(require_roles("technician"))
):
    connection = get_connection()

    try:
        connection.execute("BEGIN IMMEDIATE")
        request_hash = None
        endpoint_key = f"POST:/faults/{fault_id}/actions"
        if idempotency_key:
            request_hash, replay = _idempotency_replay(connection, current_user["id"], endpoint_key, idempotency_key, action.model_dump() if hasattr(action, "model_dump") else action.dict())
            if replay is not None:
                connection.commit()
                replay_body, replay_status = replay
                return JSONResponse(content=replay_body, status_code=replay_status)
        fault = connection.execute("""
            SELECT id, status, workflow_status
            FROM fault_reports
            WHERE id = ?
        """, (fault_id,)).fetchone()

        if fault is None:
            raise HTTPException(
                status_code=404,
                detail="Fault report not found"
            )

        ensure_fault_access(connection, fault_id, current_user)
        if action.technician_id != current_user["technician_id"]:
            raise HTTPException(status_code=403, detail="You can only record your own repair actions")

        if fault["status"] == "COMPLETED" or fault["workflow_status"] != "IN_PROGRESS":
            raise HTTPException(
                status_code=400,
                detail="Repair actions can only be recorded while the mission is in progress"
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

        create_notification(
            connection,
            "repair_action_added",
            "اقدام تعمیراتی ثبت شد",
            f"برای درخواست خرابی شماره {fault_id} یک اقدام تعمیراتی جدید ثبت شد.",
            "fault",
            fault_id,
            event_key=f"repair_action_added:{cursor.lastrowid}"
        )
        response = {
            "message": "Repair action recorded successfully",
            "action_id": cursor.lastrowid,
            "fault_id": fault_id,
            "technician_id": action.technician_id
        }
        if idempotency_key:
            _idempotency_save(connection, current_user["id"], endpoint_key, idempotency_key, request_hash, response, 200)
        connection.commit()
        return response

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


@app.get("/faults/{fault_id}/actions", dependencies=[Depends(require_roles("service_manager", "station_manager", "technician"))])
def get_repair_actions(fault_id: int, current_user: dict = Depends(get_current_user)):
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
        ensure_fault_access(connection, fault_id, current_user)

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

@app.get("/admin/users")
def get_platform_users(current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user)
    connection = get_connection()
    try:
        rows = connection.execute("""
            SELECT u.id, u.username, u.full_name, u.role, u.is_active,
                   u.is_platform_admin, u.service_company_id, sc.company_name,
                   u.technician_id, u.created_at
            FROM users u
            LEFT JOIN service_companies sc ON sc.id = u.service_company_id
            ORDER BY u.id DESC
        """).fetchall()
        return {"total": len(rows), "users": [dict(row) for row in rows]}
    finally:
        connection.close()


@app.patch("/admin/users/{user_id}/active")
def set_platform_user_active(user_id: int, is_active: bool,
                             current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user)
    if user_id == current_user["id"] and not is_active:
        raise HTTPException(status_code=400, detail="امکان غیرفعال کردن حساب مدیر کلِ واردشده وجود ندارد.")
    connection = get_connection()
    try:
        row = connection.execute("SELECT id, is_platform_admin FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="کاربر پیدا نشد.")
        if row["is_platform_admin"] and not is_active:
            other_admin = connection.execute("""
                SELECT 1 FROM users WHERE is_platform_admin = 1 AND is_active = 1 AND id != ? LIMIT 1
            """, (user_id,)).fetchone()
            if not other_admin:
                raise HTTPException(status_code=409, detail="غیرفعال کردن آخرین مدیر کل مجاز نیست.")
        connection.execute("UPDATE users SET is_active = ?, token_version = token_version + 1 WHERE id = ?",
                           (int(is_active), user_id))
        connection.commit()
        return {"message": "وضعیت کاربر به‌روزرسانی شد.", "user_id": user_id, "is_active": is_active}
    except HTTPException:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.get("/reports/me", dependencies=[Depends(require_subscription_feature("reports")), Depends(get_current_user)])
def get_role_scoped_reports(current_user: dict = Depends(get_current_user)):
    """گزارش یکپارچه با اعمال محدوده دسترسی نقش جاری."""
    role = current_user.get("role")
    if role not in ("service_manager", "station_manager", "station_operator", "technician"):
        raise HTTPException(status_code=403, detail="دسترسی به گزارش‌ها مجاز نیست.")
    connection = get_connection()
    try:
        where = []
        params = []
        if role == "service_manager" and not current_user.get("is_platform_admin"):
            where.append("fr.service_company_id = ?")
            params.append(current_user.get("service_company_id"))
        elif role in ("station_manager", "station_operator"):
            where.append("EXISTS (SELECT 1 FROM user_stations us WHERE us.station_id = fr.station_id AND us.user_id = ?)")
            params.append(current_user["id"])
        elif role == "technician":
            where.append("EXISTS (SELECT 1 FROM fault_assignments fa WHERE fa.fault_id = fr.id AND fa.technician_id = ?)")
            params.append(current_user.get("technician_id"))
        clause = ("WHERE " + " AND ".join(where)) if where else ""
        stats = connection.execute(f"""
            SELECT COUNT(*) AS total_faults,
              SUM(CASE WHEN fr.workflow_status IN ('PENDING_APPROVAL','PUBLISHED','ASSIGNED') THEN 1 ELSE 0 END) AS pending_faults,
              SUM(CASE WHEN fr.workflow_status IN ('IN_PROGRESS','WAITING_CONFIRMATION') THEN 1 ELSE 0 END) AS active_faults,
              SUM(CASE WHEN fr.workflow_status = 'COMPLETED' THEN 1 ELSE 0 END) AS completed_faults,
              SUM(CASE WHEN fr.workflow_status = 'REJECTED' THEN 1 ELSE 0 END) AS rejected_faults,
              SUM(CASE WHEN fr.priority = 'فوری' THEN 1 ELSE 0 END) AS urgent_faults,
              SUM(CASE WHEN fr.is_safety_risk = 1 THEN 1 ELSE 0 END) AS safety_risk_faults
            FROM fault_reports fr {clause}
        """, params).fetchone()
        trend_where = where + ["date(fr.created_at) >= date('now','-30 days')"]
        trend_clause = "WHERE " + " AND ".join(trend_where)
        trend = connection.execute(f"""
            SELECT substr(fr.created_at,1,10) AS label, COUNT(*) AS count
            FROM fault_reports fr {trend_clause}
            GROUP BY substr(fr.created_at,1,10)
            ORDER BY label DESC
        """, params).fetchall()
        station_rows = connection.execute(f"""
            SELECT fr.station_id, st.station_name, COUNT(*) AS total_faults,
              SUM(CASE WHEN fr.workflow_status='COMPLETED' THEN 1 ELSE 0 END) AS completed_faults,
              SUM(CASE WHEN fr.workflow_status IN ('PENDING_APPROVAL','PUBLISHED','ASSIGNED','IN_PROGRESS','WAITING_CONFIRMATION') THEN 1 ELSE 0 END) AS open_faults,
              SUM(CASE WHEN fr.priority='فوری' THEN 1 ELSE 0 END) AS urgent_faults
            FROM fault_reports fr JOIN stations st ON st.station_id=fr.station_id
            {clause} GROUP BY fr.station_id,st.station_name
            ORDER BY total_faults DESC,st.station_name LIMIT 30
        """, params).fetchall()
        company_rows = []
        if role == "service_manager" and current_user.get("is_platform_admin"):
            company_rows = connection.execute("""
                SELECT sc.id AS company_id, sc.company_name, COUNT(fr.id) AS total_faults,
                  SUM(CASE WHEN fr.workflow_status='COMPLETED' THEN 1 ELSE 0 END) AS completed_faults,
                  SUM(CASE WHEN fr.workflow_status IN ('PENDING_APPROVAL','PUBLISHED','ASSIGNED','IN_PROGRESS','WAITING_CONFIRMATION') THEN 1 ELSE 0 END) AS open_faults
                FROM service_companies sc LEFT JOIN fault_reports fr ON fr.service_company_id=sc.id
                GROUP BY sc.id,sc.company_name ORDER BY total_faults DESC,sc.company_name
            """).fetchall()
        equipment = connection.execute(f"""
            SELECT COALESCE(NULLIF(TRIM(fr.equipment_type),''),'نامشخص') AS label, COUNT(*) AS count
            FROM fault_reports fr {clause}
            GROUP BY COALESCE(NULLIF(TRIM(fr.equipment_type),''),'نامشخص')
            ORDER BY count DESC LIMIT 10
        """, params).fetchall()
        recent = connection.execute(f"""
            SELECT fr.id, fr.station_id, st.station_name, fr.equipment_type, fr.priority,
                   fr.workflow_status, fr.created_at
            FROM fault_reports fr JOIN stations st ON st.station_id = fr.station_id
            {clause} ORDER BY fr.created_at DESC, fr.id DESC LIMIT 10
        """, params).fetchall()
        tech_rows = []
        if role in ("service_manager", "station_manager"):
            tech_where = "WHERE t.service_company_id = ?" if role == "service_manager" and not current_user.get("is_platform_admin") else ""
            tech_params = [current_user.get("service_company_id")] if tech_where else []
            if role == "station_manager":
                tech_where = "WHERE EXISTS (SELECT 1 FROM fault_assignments fa JOIN fault_reports fr ON fr.id=fa.fault_id JOIN user_stations us ON us.station_id=fr.station_id WHERE fa.technician_id=t.id AND us.user_id=?)"
                tech_params = [current_user["id"]]
            tech_rows = connection.execute(f"""
                SELECT t.id AS technician_id, t.full_name, COUNT(DISTINCT fa.fault_id) AS assigned_faults,
                  COUNT(DISTINCT CASE WHEN fr.workflow_status='COMPLETED' THEN fa.fault_id END) AS completed_faults
                FROM technicians t LEFT JOIN fault_assignments fa ON fa.technician_id=t.id
                LEFT JOIN fault_reports fr ON fr.id=fa.fault_id
                {tech_where} GROUP BY t.id,t.full_name ORDER BY completed_faults DESC,assigned_faults DESC LIMIT 20
            """, tech_params).fetchall()
        return {
            "scope": "all" if role == "service_manager" and current_user.get("is_platform_admin") else ("company" if role == "service_manager" else ("station" if role in ("station_manager","station_operator") else "technician")),
            "role": role, "faults": {k: (v or 0) for k,v in dict(stats).items()},
            "trend": list(reversed([dict(r) for r in trend])),
            "equipment": [dict(r) for r in equipment],
            "stations": [dict(r) for r in station_rows],
            "companies": [dict(r) for r in company_rows],
            "technicians": [dict(r) for r in tech_rows],
            "recent_faults": [dict(r) for r in recent]
        }
    finally:
        connection.close()


@app.get("/reports/export", dependencies=[Depends(require_subscription_feature("exports"))])
def export_fault_report(
    format: Literal["csv", "xlsx", "pdf"] = "csv",
    date_from: str | None = None,
    date_to: str | None = None,
    station_id: str | None = None,
    workflow_status: str | None = None,
    priority: str | None = None,
    technician_id: int | None = None,
    current_user: dict = Depends(get_current_user)
):
    """خروجی گزارش خرابی‌ها با اعمال محدودیت مالکیت کاربر."""
    from io import BytesIO, StringIO
    import csv
    from fastapi.responses import StreamingResponse
    if current_user["role"] not in ("service_manager", "station_manager", "station_operator", "technician"):
        raise HTTPException(status_code=403, detail="دسترسی به گزارش مجاز نیست.")
    for value in (date_from, date_to):
        if value:
            try:
                datetime.strptime(value, "%Y-%m-%d")
            except ValueError:
                raise HTTPException(status_code=422, detail="تاریخ باید با قالب YYYY-MM-DD باشد.")
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="ابتدای بازه زمانی نباید بعد از انتهای آن باشد.")
    connection = get_connection()
    try:
        query = """SELECT DISTINCT fr.id, fr.station_id, s.station_name, fr.equipment_type,
                          fr.affected_area, fr.description, fr.priority, fr.workflow_status,
                          fr.created_at, t.full_name AS current_technician
                   FROM fault_reports fr
                   JOIN stations s ON s.station_id = fr.station_id
                   LEFT JOIN fault_assignments fa ON fa.fault_id = fr.id AND fa.ended_at IS NULL
                   LEFT JOIN technicians t ON t.id = fa.technician_id
                   WHERE 1=1"""
        params = []
        role = current_user["role"]
        if role == "service_manager" and not current_user.get("is_platform_admin"):
            query += " AND fr.service_company_id = ?"
            params.append(current_user.get("service_company_id"))
        elif role in ("station_manager", "station_operator"):
            query += """ AND EXISTS (SELECT 1 FROM user_stations us
                         WHERE us.station_id = fr.station_id AND us.user_id = ?)"""
            params.append(current_user["id"])
        elif role == "technician":
            query += """ AND EXISTS (SELECT 1 FROM fault_assignments mine
                         WHERE mine.fault_id = fr.id AND mine.technician_id = ?)"""
            params.append(current_user["technician_id"])
        if date_from:
            query += " AND date(fr.created_at) >= date(?)"; params.append(date_from)
        if date_to:
            query += " AND date(fr.created_at) <= date(?)"; params.append(date_to)
        if station_id:
            query += " AND fr.station_id = ?"; params.append(station_id)
        if workflow_status:
            query += " AND fr.workflow_status = ?"; params.append(workflow_status)
        if priority:
            query += " AND fr.priority = ?"; params.append(priority)
        if technician_id is not None:
            if role not in ("service_manager", "station_manager"):
                raise HTTPException(status_code=403, detail="فیلتر تعمیرکار برای نقش شما مجاز نیست.")
            query += """ AND EXISTS (SELECT 1 FROM fault_assignments tf
                         WHERE tf.fault_id = fr.id AND tf.technician_id = ?)"""
            params.append(technician_id)
        query += " ORDER BY fr.created_at DESC, fr.id DESC"
        rows = [dict(row) for row in connection.execute(query, params).fetchall()]
    finally:
        connection.close()

    columns = [
        ("شناسه خرابی", "id"), ("شناسه جایگاه", "station_id"), ("نام جایگاه", "station_name"),
        ("نوع تجهیز", "equipment_type"), ("محل خرابی", "affected_area"), ("شرح خرابی", "description"),
        ("اولویت", "priority"), ("وضعیت گردش کار", "workflow_status"), ("زمان ثبت", "created_at"),
        ("تعمیرکار فعلی", "current_technician")
    ]
    def spreadsheet_safe(value):
        """Neutralize spreadsheet formula prefixes in untrusted report values."""
        text = "" if value is None else str(value)
        probe = text.lstrip("\ufeff\t\r\n ")
        if probe.startswith(("=", "+", "-", "@")):
            return "'" + text
        return text

    if format == "csv":
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow([label for label, _ in columns])
        for row in rows:
            writer.writerow([spreadsheet_safe(row.get(key)) for _, key in columns])
        content = output.getvalue().encode("utf-8-sig")
        media_type = "text/csv; charset=utf-8"
        filename = "sookhtyar-fault-report.csv"
    elif format == "xlsx":
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font
        except ImportError:
            raise HTTPException(status_code=503, detail="برای خروجی Excel بسته openpyxl نصب نیست.")
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "گزارش خرابی‌ها"
        sheet.append([label for label, _ in columns])
        for row in rows:
            sheet.append([spreadsheet_safe(row.get(key)) for _, key in columns])
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        buffer = BytesIO()
        workbook.save(buffer)
        content = buffer.getvalue()
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        filename = "sookhtyar-fault-report.xlsx"
    else:
        try:
            import arabic_reshaper
            from bidi.algorithm import get_display
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A4, landscape
            from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
            from reportlab.lib.enums import TA_RIGHT
            from reportlab.lib.units import mm
            from reportlab.pdfbase import pdfmetrics
            from reportlab.pdfbase.ttfonts import TTFont
            from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
        except ImportError:
            raise HTTPException(status_code=503, detail="برای PDF بسته‌های reportlab، arabic-reshaper و python-bidi باید نصب باشند.")
        font_path = Path(__file__).resolve().parent.parent / "static" / "fonts" / "DejaVuSans.ttf"
        if not font_path.exists():
            raise HTTPException(status_code=503, detail="فونت فارسی گزارش PDF در نصب فعلی موجود نیست.")
        try:
            pdfmetrics.registerFont(TTFont("SookhtYarDejaVu", str(font_path)))
        except Exception:
            # ثبت دوباره فونت در اجرای چند درخواست مجاز است.
            pass
        from xml.sax.saxutils import escape as xml_escape
        def rtl(value):
            # Paragraph parses its input as XML; escape user-controlled report text first.
            text = str(value or "—")
            return get_display(arabic_reshaper.reshape(xml_escape(text)))
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle("SookhtYarTitle", parent=styles["Title"], fontName="SookhtYarDejaVu", alignment=TA_RIGHT, fontSize=13)
        cell_style = ParagraphStyle("SookhtYarCell", parent=styles["BodyText"], fontName="SookhtYarDejaVu", alignment=TA_RIGHT, fontSize=6, leading=8)
        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), rightMargin=8*mm, leftMargin=8*mm, topMargin=10*mm, bottomMargin=10*mm)
        story = [Paragraph(rtl("گزارش خرابی‌های سوختینو"), title_style), Spacer(1, 5*mm)]
        data = [[Paragraph(rtl(label), cell_style) for label, _ in columns]]
        data.extend([[Paragraph(rtl(row.get(key)), cell_style) for _, key in columns] for row in rows])
        table = Table(data, repeatRows=1)
        table.setStyle(TableStyle([
            ("FONTNAME", (0,0), (-1,-1), "SookhtYarDejaVu"),
            ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#e8edf3")),
            ("GRID", (0,0), (-1,-1), 0.35, colors.HexColor("#cbd5e1")),
            ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
            ("ALIGN", (0,0), (-1,-1), "RIGHT"),
            ("TOPPADDING", (0,0), (-1,-1), 5), ("BOTTOMPADDING", (0,0), (-1,-1), 5)
        ]))
        story.append(table)
        doc.build(story)
        content = buffer.getvalue()
        media_type = "application/pdf"
        filename = "sookhtyar-fault-report.pdf"
    return StreamingResponse(iter([content]), media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"',
                 "X-Report-Row-Count": str(len(rows))})


@app.get("/reports/summary", dependencies=[Depends(require_roles("service_manager")), Depends(require_subscription_feature("reports"))])
def get_reports_summary(current_user: dict = Depends(get_current_user)):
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
            WHERE (? = 1 OR service_company_id = ?)
        """, (int(bool(current_user.get("is_platform_admin"))), current_user.get("service_company_id"))).fetchone()

        station_stats = connection.execute("""
            SELECT COUNT(DISTINCT s.station_id) AS total_stations
            FROM stations s
            WHERE (? = 1 OR
                EXISTS (SELECT 1 FROM station_service_contracts c
                        WHERE c.station_id = s.station_id AND c.status = 'ACTIVE'
                          AND c.service_company_id = ?))
        """, (int(bool(current_user.get("is_platform_admin"))), current_user.get("service_company_id"))).fetchone()

        technician_stats = connection.execute("""
            SELECT
                COUNT(*) AS total_technicians,
                SUM(CASE
                    WHEN is_active = 1 THEN 1
                    ELSE 0
                END) AS active_technicians
            FROM technicians
            WHERE (? = 1 OR service_company_id = ?)
        """, (int(bool(current_user.get("is_platform_admin"))), current_user.get("service_company_id"))).fetchone()

        return {
            "faults": dict(fault_stats),
            "stations": dict(station_stats),
            "technicians": dict(technician_stats)
        }

    finally:
        connection.close()


@app.get("/reports/stations", dependencies=[Depends(require_roles("service_manager")), Depends(require_subscription_feature("reports"))])
def get_stations_report(current_user: dict = Depends(get_current_user)):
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
               AND (? = 1 OR f.service_company_id = ?)

            WHERE (? = 1 OR
                EXISTS (SELECT 1 FROM station_service_contracts c
                        WHERE c.station_id = s.station_id AND c.status = 'ACTIVE'
                          AND c.service_company_id = ?)
                OR EXISTS (SELECT 1 FROM fault_reports fh
                           WHERE fh.station_id = s.station_id
                             AND fh.service_company_id = ?))

            GROUP BY
                s.station_id,
                s.station_name,
                s.city_or_district,
                s.county

            ORDER BY
                total_faults DESC,
                s.station_name ASC
        """, (
            int(bool(current_user.get("is_platform_admin"))),
            current_user.get("service_company_id"),
            int(bool(current_user.get("is_platform_admin"))),
            current_user.get("service_company_id"),
            current_user.get("service_company_id")
        )).fetchall()

        return {
            "total_stations": len(reports),
            "stations": [dict(row) for row in reports]
        }

    finally:
        connection.close()


@app.get("/reports/technicians", dependencies=[Depends(require_roles("service_manager")), Depends(require_subscription_feature("reports"))])
def get_technicians_report(current_user: dict = Depends(get_current_user)):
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
            WHERE (? = 1 OR t.service_company_id = ?)

            ORDER BY
                total_repair_actions DESC,
                total_assignments DESC,
                t.full_name ASC
        """, (int(bool(current_user.get("is_platform_admin"))), current_user.get("service_company_id"))).fetchall()

        return {
            "total_technicians": len(reports),
            "technicians": [dict(row) for row in reports]
        }


    finally:
        connection.close()


# ---------- پیام‌های «تماس با ما»، صندوق درخواست‌های مدیر سامانه و سطح دسترسی ----------
def initialize_contact_messages():
    connection = get_connection()
    try:
        connection.execute("""CREATE TABLE IF NOT EXISTS contact_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, phone TEXT NOT NULL,
            email TEXT, subject TEXT NOT NULL, message TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'NEW', created_at TEXT NOT NULL)""")
        connection.commit()
    finally:
        connection.close()


initialize_contact_messages()


class ContactMessageCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    phone: str = Field(min_length=7, max_length=30)
    email: str | None = Field(default=None, max_length=180)
    subject: Literal["demo", "station", "company", "support", "other", "subscription"]
    message: str = Field(min_length=2, max_length=3000)


@app.post("/public/contact", status_code=201)
def create_contact_message(data: ContactMessageCreate):
    phone = data.phone.translate(FA_DIGITS).strip()
    connection = get_connection()
    try:
        recent = connection.execute(
            "SELECT COUNT(*) FROM contact_messages WHERE phone = ? AND substr(created_at, 1, 13) = ?",
            (phone, iran_now()[:13])).fetchone()[0]
        if recent >= 5:
            raise HTTPException(status_code=429, detail="تعداد پیام‌ها زیاد است؛ کمی بعد دوباره تلاش کنید.")
        message_id = connection.execute(
            """INSERT INTO contact_messages (name, phone, email, subject, message, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (data.name.strip(), phone, (data.email or "").strip() or None,
             data.subject, data.message.strip(), iran_now())).lastrowid
        admins = [r["id"] for r in connection.execute(
            "SELECT id FROM users WHERE is_platform_admin = 1 AND is_active = 1").fetchall()]
        create_notification(connection, "contact_message", "پیام جدید از وب‌سایت",
                            f"{data.name.strip()} ({phone}) پیام تازه‌ای فرستاد.",
                            "contact_message", message_id, admins,
                            event_key=f"contact_message:{message_id}")
        connection.commit()
        return {"message": "پیام شما ثبت شد و برای مدیر سامانه ارسال شد.", "id": message_id}
    finally:
        connection.close()


@app.get("/admin/inbox")
def admin_inbox(current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user)
    connection = get_connection()
    try:
        messages = connection.execute("SELECT * FROM contact_messages ORDER BY id DESC LIMIT 200").fetchall()
        subscriptions = connection.execute("""
            SELECT s.id, s.account_type, s.account_id, s.status, p.name AS plan_name,
                   COALESCE(st.station_name, sc.company_name) AS account_name
            FROM subscriptions s JOIN subscription_plans p ON p.id = s.plan_id
            LEFT JOIN stations st ON s.account_type = 'station' AND st.station_id = s.account_id
            LEFT JOIN service_companies sc ON s.account_type = 'service_company' AND CAST(sc.id AS TEXT) = s.account_id
            WHERE s.status = 'PENDING' ORDER BY s.id DESC""").fetchall()
        return {"messages": [dict(r) for r in messages], "subscriptions": [dict(r) for r in subscriptions]}
    finally:
        connection.close()


@app.post("/admin/inbox/{message_id}/done")
def admin_inbox_done(message_id: int, current_user: dict = Depends(get_current_user)):
    require_platform_admin(current_user)
    connection = get_connection()
    try:
        changed = connection.execute("UPDATE contact_messages SET status = 'DONE' WHERE id = ?", (message_id,)).rowcount
        if not changed:
            raise HTTPException(status_code=404, detail="پیام پیدا نشد.")
        connection.commit()
        return {"message": "پیگیری شد."}
    finally:
        connection.close()


@app.get("/subscriptions/me/features")
def my_subscription_features(current_user: dict = Depends(get_current_user)):
    connection = get_connection()
    try:
        tier, _ = get_user_subscription_tier(connection, current_user)
        return {"tier": tier, "features": sorted(TIER_FEATURES.get(tier, TIER_FEATURES["free"])),
                "tiers": {name: sorted(items) for name, items in TIER_FEATURES.items()}}
    finally:
        connection.close()


@app.middleware("http")
async def revalidate_frontend_files(request, call_next):
    """مرورگر پیش از استفاده از نسخهٔ ذخیره‌شده، تغییر فایل‌های ظاهری را بررسی کند."""
    response = await call_next(request)
    if request.url.path.startswith(("/site/", "/static/")):
        response.headers["Cache-Control"] = "no-cache"
    return response


BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

app.mount(
    "/static",
    StaticFiles(directory=STATIC_DIR),
    name="static"
)

SITE_DIR = BASE_DIR / "site"

app.mount(
    "/site",
    StaticFiles(directory=SITE_DIR),
    name="public-site"
)

@app.get("/reports/fault-trend", dependencies=[Depends(require_roles("service_manager")), Depends(require_subscription_feature("reports")), Depends(require_subscription_feature("advanced_analytics"))])
def get_fault_trend(
    period: Literal["daily", "weekly", "monthly"] = "daily",
    current_user: dict = Depends(get_current_user)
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
            WHERE (? = 1 OR service_company_id = ?)
            GROUP BY period
            ORDER BY period DESC
            LIMIT ?
        """, (
            int(bool(current_user.get("is_platform_admin"))),
            current_user.get("service_company_id"),
            30 if period == "daily" else 12,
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


@app.get("/reports/equipment", dependencies=[Depends(require_roles("service_manager")), Depends(require_subscription_feature("reports")), Depends(require_subscription_feature("advanced_analytics"))])
def get_equipment_report(current_user: dict = Depends(get_current_user)):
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
            WHERE (? = 1 OR service_company_id = ?)

            GROUP BY equipment_type

            ORDER BY total_faults DESC
        """, (int(bool(current_user.get("is_platform_admin"))), current_user.get("service_company_id"))).fetchall()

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

@app.post("/maintenance/plans", status_code=201, dependencies=[Depends(require_roles("service_manager", "station_manager")), Depends(require_subscription_feature("maintenance"))])
def create_maintenance_plan(plan: MaintenancePlanCreate, current_user: dict = Depends(require_roles("service_manager", "station_manager"))):
    connection = get_connection()

    try:
        if current_user["role"] in ("station_manager", "service_manager") and not has_station_access(connection, plan.station_id, current_user):
            raise HTTPException(status_code=404, detail="Station not found")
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

        create_notification(
            connection,
            "maintenance_plan_created",
            "برنامه سرویس دوره‌ای جدید",
            f"برای تجهیز {plan.equipment_type} در جایگاه {plan.station_id} برنامه سرویس جدید ثبت شد.",
            "maintenance_plan",
            cursor.lastrowid,
            event_key=f"maintenance_plan_created:{cursor.lastrowid}"
        )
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
@app.get("/maintenance/plans", dependencies=[Depends(require_roles("service_manager", "station_manager")), Depends(require_subscription_feature("maintenance"))])
def get_maintenance_plans(
    station_id: str | None = None,
    is_active: bool | None = None,
    current_user: dict = Depends(get_current_user)
):
    connection = get_connection()

    try:
        generate_maintenance_due_notifications(connection)
        connection.commit()
        query = """
            SELECT
                mp.*,
                s.station_name,

                CASE
                    WHEN mp.is_active = 0 THEN 'غیرفعال'
                    WHEN mp.next_service_date < ?
                        THEN 'عقب‌افتاده'
                    WHEN mp.next_service_date = ?
                        THEN 'سررسید امروز'
                    WHEN mp.next_service_date <= ?
                        THEN 'نزدیک به موعد'
                    ELSE 'برنامه‌ریزی‌شده'
                END AS service_status

            FROM maintenance_plans mp

            JOIN stations s
                ON mp.station_id = s.station_id

            WHERE 1 = 1
        """

        today = datetime.now(IRAN_TZ).date()
        params = [today.isoformat(), today.isoformat(), (today + timedelta(days=7)).isoformat()]

        if current_user["role"] == "station_manager":
            query += " AND mp.station_id IN (SELECT station_id FROM user_stations WHERE user_id = ?)"
            params.append(current_user["id"])
        elif current_user["role"] == "service_manager" and not current_user.get("is_platform_admin"):
            query += """ AND mp.station_id IN (
                SELECT station_id FROM station_service_contracts
                WHERE service_company_id = ? AND status = 'ACTIVE'
            )"""
            params.append(current_user.get("service_company_id"))
        if station_id:
            if current_user["role"] in ("station_manager", "service_manager") and not has_station_access(connection, station_id, current_user):
                raise HTTPException(status_code=404, detail="Station not found")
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
@app.get("/maintenance/plans/{plan_id}", dependencies=[Depends(require_roles("service_manager", "station_manager")), Depends(require_subscription_feature("maintenance"))])
def get_maintenance_plan(plan_id: int, current_user: dict = Depends(get_current_user)):
    connection = get_connection()

    try:
        plan = connection.execute("""
            SELECT
                mp.*,
                s.station_name,

                CASE
                    WHEN mp.is_active = 0 THEN 'غیرفعال'
                    WHEN mp.next_service_date < ?
                        THEN 'عقب‌افتاده'
                    WHEN mp.next_service_date = ?
                        THEN 'سررسید امروز'
                    WHEN mp.next_service_date <= ?
                        THEN 'نزدیک به موعد'
                    ELSE 'برنامه‌ریزی‌شده'
                END AS service_status

            FROM maintenance_plans mp

            JOIN stations s
                ON mp.station_id = s.station_id

            WHERE mp.id = ?
        """, (
            datetime.now(IRAN_TZ).date().isoformat(),
            datetime.now(IRAN_TZ).date().isoformat(),
            (datetime.now(IRAN_TZ).date() + timedelta(days=7)).isoformat(),
            plan_id
        )).fetchone()

        if plan is None:
            raise HTTPException(
                status_code=404,
                detail="Maintenance plan not found"
            )
        if current_user["role"] in ("station_manager", "service_manager") and not has_station_access(connection, plan["station_id"], current_user):
            raise HTTPException(status_code=404, detail="Maintenance plan not found")

        return dict(plan)

    finally:
        connection.close()



# ویرایش برنامه سرویس
@app.put("/maintenance/plans/{plan_id}", dependencies=[Depends(require_roles("service_manager", "station_manager")), Depends(require_subscription_feature("maintenance"))])
def update_maintenance_plan(
    plan_id: int,
    plan: MaintenancePlanUpdate,
    current_user: dict = Depends(get_current_user)
):
    connection = get_connection()

    try:
        existing = connection.execute("""
            SELECT id, station_id
            FROM maintenance_plans
            WHERE id = ?
        """, (plan_id,)).fetchone()

        if existing is None:
            raise HTTPException(
                status_code=404,
                detail="Maintenance plan not found"
            )
        if current_user["role"] in ("station_manager", "service_manager") and not has_station_access(connection, existing["station_id"], current_user):
            raise HTTPException(status_code=404, detail="Maintenance plan not found")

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
@app.patch("/maintenance/plans/{plan_id}/deactivate", dependencies=[Depends(require_roles("service_manager", "station_manager")), Depends(require_subscription_feature("maintenance"))])
def deactivate_maintenance_plan(plan_id: int, current_user: dict = Depends(get_current_user)):
    connection = get_connection()

    try:
        plan = connection.execute("""
            SELECT id, is_active, station_id
            FROM maintenance_plans
            WHERE id = ?
        """, (plan_id,)).fetchone()

        if plan is None:
            raise HTTPException(
                status_code=404,
                detail="Maintenance plan not found"
            )
        if current_user["role"] in ("station_manager", "service_manager") and not has_station_access(connection, plan["station_id"], current_user):
            raise HTTPException(status_code=404, detail="Maintenance plan not found")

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

@app.post("/maintenance/plans/{plan_id}/records", status_code=201, dependencies=[Depends(require_roles("service_manager", "station_manager")), Depends(require_subscription_feature("maintenance"))])
def create_maintenance_record(
    plan_id: int,
    record: MaintenanceRecordCreate,
    current_user: dict = Depends(require_roles("service_manager", "station_manager"))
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
        if current_user["role"] in ("station_manager", "service_manager") and not has_station_access(connection, plan["station_id"], current_user):
            raise HTTPException(status_code=404, detail="Maintenance plan not found")
        if current_user["role"] == "technician":
            if record.technician_id not in (None, current_user["technician_id"]):
                raise HTTPException(status_code=403, detail="You can only record your own work")
            record = record.model_copy(update={"technician_id": current_user["technician_id"]})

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
                SELECT id, is_active, service_company_id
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
            active_contract = connection.execute("""
                SELECT service_company_id FROM station_service_contracts
                WHERE station_id = ? AND status = 'ACTIVE'
            """, (plan["station_id"],)).fetchone()
            if active_contract and technician["service_company_id"] != active_contract["service_company_id"]:
                raise HTTPException(status_code=403, detail="تعمیرکار انتخاب‌شده متعلق به شرکت خدماتی طرف قرارداد این جایگاه نیست.")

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
            related_id=plan_id,
            event_key=f"maintenance_record_created:{cursor.lastrowid}"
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
@app.get("/maintenance/plans/{plan_id}/records", dependencies=[Depends(require_roles("service_manager", "station_manager")), Depends(require_subscription_feature("maintenance"))])
def get_maintenance_records(plan_id: int, current_user: dict = Depends(get_current_user)):
    connection = get_connection()

    try:
        plan = connection.execute("""
            SELECT id, station_id
            FROM maintenance_plans
            WHERE id = ?
        """, (plan_id,)).fetchone()

        if plan is None:
            raise HTTPException(
                status_code=404,
                detail="Maintenance plan not found"
            )
        if current_user["role"] in ("station_manager", "service_manager") and not has_station_access(connection, plan["station_id"], current_user):
            raise HTTPException(status_code=404, detail="Maintenance plan not found")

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

@app.get("/maintenance/statistics", dependencies=[Depends(require_roles("service_manager", "station_manager")), Depends(require_subscription_feature("maintenance"))])
def get_maintenance_statistics(current_user: dict = Depends(get_current_user)):
    connection = get_connection()
    try:
        generate_maintenance_due_notifications(connection)
        connection.commit()
        today_str = datetime.now(IRAN_TZ).date().isoformat()
        next_week = (datetime.now(IRAN_TZ).date() + timedelta(days=7)).isoformat()
        station_filter = ""
        params = [today_str, today_str, today_str, next_week]
        if current_user["role"] == "station_manager":
            station_filter = " WHERE station_id IN (SELECT station_id FROM user_stations WHERE user_id = ?)"
            params.append(current_user["id"])
        elif current_user["role"] == "service_manager" and not current_user.get("is_platform_admin"):
            station_filter = """ WHERE station_id IN (
                SELECT station_id FROM station_service_contracts
                WHERE service_company_id = ? AND status = 'ACTIVE'
            )"""
            params.append(current_user.get("service_company_id"))
        statistics = connection.execute(f"""
            SELECT COUNT(*) AS total_plans,
                SUM(CASE WHEN is_active = 1 THEN 1 ELSE 0 END) AS active_plans,
                SUM(CASE WHEN is_active = 0 THEN 1 ELSE 0 END) AS inactive_plans,
                SUM(CASE WHEN is_active = 1 AND next_service_date < ? THEN 1 ELSE 0 END) AS overdue_services,
                SUM(CASE WHEN is_active = 1 AND next_service_date = ? THEN 1 ELSE 0 END) AS due_today,
                SUM(CASE WHEN is_active = 1 AND next_service_date > ? AND next_service_date <= ? THEN 1 ELSE 0 END) AS upcoming_services
            FROM maintenance_plans
            {station_filter}
        """, params).fetchone()
        records_sql = "SELECT COUNT(*) AS total FROM maintenance_records mr JOIN maintenance_plans mp ON mp.id = mr.plan_id"
        records_params = []
        if current_user["role"] == "station_manager":
            records_sql += " WHERE mp.station_id IN (SELECT station_id FROM user_stations WHERE user_id = ?)"
            records_params.append(current_user["id"])
        elif current_user["role"] == "service_manager" and not current_user.get("is_platform_admin"):
            records_sql += """ WHERE mp.station_id IN (
                SELECT station_id FROM station_service_contracts
                WHERE service_company_id = ? AND status = 'ACTIVE'
            )"""
            records_params.append(current_user.get("service_company_id"))
        total_records = connection.execute(records_sql, records_params).fetchone()["total"]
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
# مرکز اعلان‌ها - اختصاصی هر کاربر
# =========================================================

# دریافت فهرست اعلان‌های کاربر واردشده
@app.patch("/faults/{fault_id}/priority", dependencies=[Depends(require_roles("service_manager"))])
def change_fault_priority(fault_id: int, data: dict, current_user: dict = Depends(get_current_user)):
    priority = data.get("priority")
    reason = str(data.get("reason") or "").strip()
    if priority not in ("فوری", "متوسط", "عادی") or len(reason) < 3:
        raise HTTPException(status_code=422, detail="اولویت معتبر و دلیل حداقل سه نویسه‌ای لازم است")
    connection = get_connection()
    try:
        fault = connection.execute("SELECT id, station_id, priority FROM fault_reports WHERE id = ?", (fault_id,)).fetchone()
        if fault is None:
            raise HTTPException(status_code=404, detail="Fault report not found")
        ensure_fault_access(connection, fault_id, current_user)
        state = connection.execute("SELECT workflow_status FROM fault_reports WHERE id = ?", (fault_id,)).fetchone()["workflow_status"]
        if state in ("COMPLETED", "CANCELLED", "REJECTED"):
            raise HTTPException(status_code=409, detail="اولویت درخواست در وضعیت نهایی قابل تغییر نیست")
        old = fault["priority"]
        connection.execute("UPDATE fault_reports SET priority = ?, priority_reason = ? WHERE id = ?", (priority, reason, fault_id))
        connection.execute("""INSERT INTO fault_workflow_history (fault_id, actor_user_id, event_type, old_workflow_status, new_workflow_status, reason) VALUES (?, ?, 'PRIORITY_CHANGED', NULL, NULL, ?)""", (fault_id, current_user["id"], f"اولویت از {old} به {priority} تغییر کرد: {reason}"))
        connection.commit()
        return {"message": "Priority updated", "fault_id": fault_id, "old_priority": old, "priority": priority}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.post("/faults/{fault_id}/cancel", dependencies=[Depends(require_roles("station_manager", "station_operator"))])
def cancel_fault(fault_id: int, data: FaultDecision, current_user: dict = Depends(get_current_user)):
    if not data.reason or len(data.reason.strip()) < 3:
        raise HTTPException(status_code=422, detail="برای لغو درخواست، ذکر دلیل الزامی است")
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        fault = connection.execute("SELECT id, station_id, workflow_status FROM fault_reports WHERE id = ?", (fault_id,)).fetchone()
        if fault is None:
            raise HTTPException(status_code=404, detail="Fault report not found")
        if not has_station_access(connection, fault["station_id"], current_user):
            raise HTTPException(status_code=404, detail="Fault report not found")
        if fault["workflow_status"] not in ("PENDING_APPROVAL", "REJECTED", "PUBLISHED"):
            raise HTTPException(status_code=409, detail="این درخواست در مرحله فعلی قابل لغو نیست")
        connection.execute("UPDATE fault_reports SET workflow_status = 'CANCELLED' WHERE id = ?", (fault_id,))
        cancellation_history = connection.execute("""INSERT INTO fault_workflow_history (fault_id, actor_user_id, event_type, old_workflow_status, new_workflow_status, reason) VALUES (?, ?, 'CANCELLED', ?, 'CANCELLED', ?)""", (fault_id, current_user["id"], fault["workflow_status"], data.reason.strip()))
        create_notification(connection, "fault_cancelled", "درخواست خرابی لغو شد", f"درخواست خرابی {fault_id} لغو شد. دلیل: {data.reason.strip()}", "fault", fault_id, event_key=f"fault_cancelled:{cancellation_history.lastrowid}")
        connection.commit()
        return {"message": "Fault cancelled", "fault_id": fault_id, "workflow_status": "CANCELLED"}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


# =========================================================
# مدیریت کاربران و گردش کار نقش‌محور خرابی‌ها
# =========================================================

@app.get("/users", dependencies=[Depends(require_roles("service_manager"))])
def list_users(current_user: dict = Depends(get_current_user)):
    connection = get_connection()
    try:
        rows = connection.execute("""
            SELECT u.id, u.username, u.full_name, u.role, u.technician_id,
                   u.is_active, u.created_at,
                   (
                       SELECT GROUP_CONCAT(us2.station_id)
                       FROM user_stations us2
                       WHERE us2.user_id = u.id
                         AND (? = 1 OR EXISTS (
                             SELECT 1 FROM station_service_contracts cs
                             WHERE cs.station_id = us2.station_id
                               AND cs.service_company_id = ?
                               AND cs.status = 'ACTIVE'
                         ))
                   ) AS station_ids,
                   t.specialty AS technician_specialty
            FROM users u
            LEFT JOIN technicians t ON t.id = u.technician_id
            WHERE (? = 1 OR
                   u.service_company_id = ? OR
                   EXISTS (
                       SELECT 1 FROM user_stations ux
                       JOIN station_service_contracts cx
                         ON cx.station_id = ux.station_id AND cx.status = 'ACTIVE'
                       WHERE ux.user_id = u.id AND cx.service_company_id = ?
                   ))
            ORDER BY u.id DESC
        """, (
            int(bool(current_user.get("is_platform_admin"))),
            current_user.get("service_company_id"),
            int(bool(current_user.get("is_platform_admin"))),
            current_user.get("service_company_id"),
            current_user.get("service_company_id")
        )).fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()


@app.post("/users", status_code=201, dependencies=[Depends(require_roles("service_manager"))])
def create_user(data: UserCreate, current_user: dict = Depends(get_current_user)):
    connection = get_connection()
    try:
        if data.role == "technician":
            if not data.technician_id:
                raise HTTPException(status_code=400, detail="برای حساب تعمیرکار باید technician_id مشخص شود")
            tech = connection.execute("""
                SELECT id, service_company_id FROM technicians
                WHERE id = ? AND is_active = 1
                  AND (? = 1 OR service_company_id = ?)
            """, (data.technician_id, int(bool(current_user.get("is_platform_admin"))), current_user.get("service_company_id"))).fetchone()
            if tech is None:
                raise HTTPException(status_code=404, detail="Technician not found")
            if data.station_ids:
                raise HTTPException(status_code=400, detail="حساب تعمیرکار به جایگاه متصل نمی‌شود")
        else:
            if data.technician_id is not None:
                raise HTTPException(status_code=400, detail="technician_id فقط برای نقش تعمیرکار مجاز است")
            if not data.station_ids:
                raise HTTPException(status_code=400, detail="حداقل یک جایگاه باید انتخاب شود")
            if data.role == "station_operator" and len(set(data.station_ids)) != 1:
                raise HTTPException(status_code=400, detail="اپراتور فقط به یک جایگاه متصل می‌شود")
            for station_id in set(data.station_ids):
                exists = connection.execute("""
                    SELECT 1 FROM stations s
                    WHERE s.station_id = ?
                      AND (? = 1 OR EXISTS (
                        SELECT 1 FROM station_service_contracts c
                        WHERE c.station_id = s.station_id
                          AND c.service_company_id = ?
                          AND c.status = 'ACTIVE'
                      ))
                """, (station_id, int(bool(current_user.get("is_platform_admin"))), current_user.get("service_company_id"))).fetchone()
                if not exists:
                    raise HTTPException(status_code=404, detail=f"جایگاه {station_id} در محدوده شرکت شما نیست یا پیدا نشد")
        cursor = connection.execute("""
            INSERT INTO users (
                username, password_hash, full_name, role, technician_id,
                is_active, created_at, service_company_id
            )
            VALUES (?, ?, ?, ?, ?, 1, ?, ?)
        """, (
            data.username.strip(), hash_password(data.password), data.full_name.strip(),
            data.role, data.technician_id, iran_now(),
            current_user.get("service_company_id") if data.role == "technician" else None
        ))
        user_id = cursor.lastrowid
        for station_id in set(data.station_ids):
            connection.execute("INSERT INTO user_stations (user_id, station_id) VALUES (?, ?)", (user_id, station_id))
        connection.commit()
        return {"message": "User created successfully", "user_id": user_id}
    except HTTPException:
        connection.rollback()
        raise
    except Exception as exc:
        connection.rollback()
        if "UNIQUE constraint failed: users.username" in str(exc):
            raise HTTPException(status_code=409, detail="این نام کاربری قبلاً ثبت شده است")
        if "UNIQUE constraint failed: users.technician_id" in str(exc):
            raise HTTPException(status_code=409, detail="برای این تعمیرکار قبلاً حساب کاربری ساخته شده است")
        raise
    finally:
        connection.close()


@app.put("/users/{user_id}", dependencies=[Depends(require_roles("service_manager"))])
def update_user(user_id: int, data: UserUpdate, current_user: dict = Depends(get_current_user)):
    connection = get_connection()
    try:
        user = connection.execute("""
            SELECT * FROM users
            WHERE id = ?
              AND (? = 1 OR service_company_id = ? OR (
                EXISTS (
                    SELECT 1 FROM user_stations us
                    JOIN station_service_contracts c
                      ON c.station_id = us.station_id AND c.status = 'ACTIVE'
                    WHERE us.user_id = users.id AND c.service_company_id = ?
                )
                AND NOT EXISTS (
                    SELECT 1 FROM user_stations us2
                    WHERE us2.user_id = users.id
                      AND NOT EXISTS (
                          SELECT 1 FROM station_service_contracts c2
                          WHERE c2.station_id = us2.station_id
                            AND c2.service_company_id = ?
                            AND c2.status = 'ACTIVE'
                      )
                )
              ))
        """, (user_id, int(bool(current_user.get("is_platform_admin"))),
              current_user.get("service_company_id"), current_user.get("service_company_id"),
              current_user.get("service_company_id"))).fetchone()
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        if user["role"] == "service_manager" and not current_user.get("is_platform_admin"):
            raise HTTPException(status_code=403, detail="مدیر شرکت فقط توسط مدیر کل سامانه قابل مدیریت است.")
        if user["is_platform_admin"] and data.is_active is False:
            raise HTTPException(status_code=403, detail="غیرفعال‌سازی حساب مدیر کل سامانه مجاز نیست.")

        if data.station_ids is not None:
            station_ids = list(dict.fromkeys(sid.strip() for sid in data.station_ids if sid and sid.strip()))
            if user["role"] in ("station_manager", "station_operator") and not station_ids:
                raise HTTPException(status_code=400, detail="کاربر جایگاه باید حداقل به یک جایگاه متصل باشد")
            if user["role"] == "station_operator" and len(station_ids) != 1:
                raise HTTPException(status_code=400, detail="اپراتور فقط به یک جایگاه متصل می‌شود")
            if user["role"] == "technician" and station_ids:
                raise HTTPException(status_code=400, detail="تعمیرکار به جایگاه متصل نمی‌شود")
            for sid in station_ids:
                if not connection.execute("""
                    SELECT 1 FROM stations s
                    WHERE s.station_id = ?
                      AND (? = 1 OR EXISTS (
                        SELECT 1 FROM station_service_contracts c
                        WHERE c.station_id = s.station_id
                          AND c.service_company_id = ?
                          AND c.status = 'ACTIVE'
                      ))
                """, (sid, int(bool(current_user.get("is_platform_admin"))), current_user.get("service_company_id"))).fetchone():
                    raise HTTPException(status_code=404, detail=f"جایگاه {sid} در محدوده شرکت شما نیست یا پیدا نشد")
            connection.execute("DELETE FROM user_stations WHERE user_id = ?", (user_id,))
            for sid in station_ids:
                connection.execute(
                    "INSERT INTO user_stations (user_id, station_id) VALUES (?, ?)",
                    (user_id, sid)
                )

        if data.is_active is not None:
            connection.execute(
                "UPDATE users SET is_active = ? WHERE id = ?",
                (int(data.is_active), user_id)
            )
            if user["technician_id"]:
                connection.execute(
                    "UPDATE technicians SET is_active = ? WHERE id = ?",
                    (int(data.is_active), user["technician_id"])
                )

        if data.full_name is not None:
            connection.execute(
                "UPDATE users SET full_name = ? WHERE id = ?",
                (data.full_name.strip(), user_id)
            )

        connection.commit()
        return {"message": "User updated successfully", "user_id": user_id}
    except HTTPException:
        connection.rollback()
        raise
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.patch("/users/{user_id}/password", dependencies=[Depends(require_roles("service_manager"))])
def reset_user_password(user_id: int, data: PasswordResetRequest, current_user: dict = Depends(get_current_user)):
    """بازنشانی رمز کاربر توسط مدیر شرکت؛ مستقل از ویرایش مشخصات حساب."""
    connection = get_connection()
    try:
        user = connection.execute("""
            SELECT id, role FROM users
            WHERE id = ?
              AND (? = 1 OR service_company_id = ? OR (
                EXISTS (
                    SELECT 1 FROM user_stations us
                    JOIN station_service_contracts c
                      ON c.station_id = us.station_id AND c.status = 'ACTIVE'
                    WHERE us.user_id = users.id AND c.service_company_id = ?
                )
                AND NOT EXISTS (
                    SELECT 1 FROM user_stations us2
                    WHERE us2.user_id = users.id
                      AND NOT EXISTS (
                          SELECT 1 FROM station_service_contracts c2
                          WHERE c2.station_id = us2.station_id
                            AND c2.service_company_id = ?
                            AND c2.status = 'ACTIVE'
                      )
                )
              ))
        """, (user_id, int(bool(current_user.get("is_platform_admin"))),
              current_user.get("service_company_id"), current_user.get("service_company_id"),
              current_user.get("service_company_id"))).fetchone()
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        if user["role"] == "service_manager" and (
            not current_user.get("is_platform_admin") or user_id == current_user["id"]
        ):
            raise HTTPException(
                status_code=403,
                detail="رمز مدیر شرکت فقط توسط مدیر کل سامانه قابل بازنشانی است؛ برای حساب خودتان از تغییر رمز استفاده کنید."
            )

        connection.execute(
            "UPDATE users SET password_hash = ?, token_version = token_version + 1 WHERE id = ?",
            (hash_password(data.new_password), user_id)
        )
        connection.commit()
        return {"message": "رمز عبور کاربر با موفقیت بازنشانی شد.", "user_id": user_id}
    except HTTPException:
        connection.rollback()
        raise
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.post("/faults/{fault_id}/approve", dependencies=[Depends(require_roles("station_manager"))])
def approve_fault(fault_id: int, decision: FaultDecision, current_user: dict = Depends(get_current_user)):
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        fault = connection.execute("SELECT * FROM fault_reports WHERE id = ?", (fault_id,)).fetchone()
        if fault is None:
            raise HTTPException(status_code=404, detail="Fault report not found")
        ensure_station_manager_access(connection, fault["station_id"], current_user)
        if fault["workflow_status"] != "PENDING_APPROVAL":
            raise HTTPException(status_code=409, detail="این درخواست در انتظار تأیید نیست")
        connection.execute("UPDATE fault_reports SET workflow_status = 'PUBLISHED' WHERE id = ?", (fault_id,))
        connection.execute("""INSERT INTO fault_workflow_history (fault_id, actor_user_id, event_type, old_workflow_status, new_workflow_status, reason) VALUES (?, ?, 'APPROVED', 'PENDING_APPROVAL', 'PUBLISHED', ?)""", (fault_id, current_user["id"], decision.reason))
        create_notification(connection, "fault_approved", "درخواست خرابی تأیید شد", f"درخواست خرابی شماره {fault_id} تأیید و برای تعمیرکاران واجد تخصص منتشر شد.", "fault", fault_id, event_key=f"fault_approved:{fault_id}")
        connection.commit()
        return {"message": "Fault approved and published", "fault_id": fault_id, "workflow_status": "PUBLISHED"}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.post("/faults/{fault_id}/reject", dependencies=[Depends(require_roles("station_manager"))])
def reject_fault(fault_id: int, decision: FaultDecision, current_user: dict = Depends(get_current_user)):
    if not decision.reason or len(decision.reason.strip()) < 3:
        raise HTTPException(status_code=422, detail="برای رد درخواست، ذکر دلیل الزامی است")
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        fault = connection.execute("SELECT * FROM fault_reports WHERE id = ?", (fault_id,)).fetchone()
        if fault is None:
            raise HTTPException(status_code=404, detail="Fault report not found")
        ensure_station_manager_access(connection, fault["station_id"], current_user)
        if fault["workflow_status"] != "PENDING_APPROVAL":
            raise HTTPException(status_code=409, detail="این درخواست در انتظار تأیید نیست")
        connection.execute("UPDATE fault_reports SET workflow_status = 'REJECTED' WHERE id = ?", (fault_id,))
        connection.execute("""INSERT INTO fault_workflow_history (fault_id, actor_user_id, event_type, old_workflow_status, new_workflow_status, reason) VALUES (?, ?, 'REJECTED', 'PENDING_APPROVAL', 'REJECTED', ?)""", (fault_id, current_user["id"], decision.reason.strip()))
        create_notification(connection, "fault_rejected", "درخواست خرابی رد شد", f"درخواست خرابی شماره {fault_id} رد شد. دلیل: {decision.reason.strip()}", "fault", fault_id, event_key=f"fault_rejected:{fault_id}")
        connection.commit()
        return {"message": "Fault rejected", "fault_id": fault_id, "workflow_status": "REJECTED"}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.post("/faults/{fault_id}/accept", dependencies=[Depends(require_roles("technician"))])
def accept_fault(fault_id: int, current_user: dict = Depends(get_current_user)):
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        tech = connection.execute("SELECT id, specialty, is_active, full_name FROM technicians WHERE id = ?", (current_user["technician_id"],)).fetchone()
        if tech is None or not tech["is_active"]:
            raise HTTPException(status_code=403, detail="حساب تعمیرکار فعال نیست")
        fault = connection.execute("SELECT * FROM fault_reports WHERE id = ?", (fault_id,)).fetchone()
        if fault is None:
            raise HTTPException(status_code=404, detail="Fault report not found")
        if fault["workflow_status"] != "PUBLISHED":
            raise HTTPException(status_code=409, detail="این مأموریت دیگر آزاد نیست")
        if fault["service_company_id"] != current_user.get("service_company_id"):
            raise HTTPException(status_code=404, detail="این مأموریت در محدوده شرکت شما نیست.")
        active_elsewhere = connection.execute("""
            SELECT fault_id
            FROM fault_assignments
            WHERE technician_id = ?
              AND ended_at IS NULL
            LIMIT 1
        """, (tech["id"],)).fetchone()
        if False and active_elsewhere:  # چند مأموریت هم‌زمان مجاز است
            raise HTTPException(
                status_code=409,
                detail=f"ابتدا مأموریت فعال شماره {active_elsewhere['fault_id']} را به پایان برسانید."
            )
        active = connection.execute("SELECT id FROM fault_assignments WHERE fault_id = ? AND ended_at IS NULL", (fault_id,)).fetchone()
        if active:
            raise HTTPException(status_code=409, detail="این مأموریت قبلاً پذیرفته شده است")
        connection.execute("INSERT INTO fault_assignments (fault_id, technician_id, notes) VALUES (?, ?, ?)", (fault_id, tech["id"], "پذیرش مأموریت توسط تعمیرکار"))
        connection.execute("UPDATE fault_reports SET workflow_status = 'IN_PROGRESS', status = 'IN_PROGRESS' WHERE id = ?", (fault_id,))
        connection.execute("""INSERT INTO fault_workflow_history (fault_id, actor_user_id, event_type, old_workflow_status, new_workflow_status) VALUES (?, ?, 'ACCEPTED', 'PUBLISHED', 'IN_PROGRESS')""", (fault_id, current_user["id"]))
        connection.execute("""INSERT INTO fault_status_history (fault_id, old_status, new_status, changed_at) VALUES (?, 'NEW', 'IN_PROGRESS', ?)""", (fault_id, iran_now()))
        create_notification(connection, "mission_accepted", "مأموریت پذیرفته شد", f"تعمیرکار {tech['full_name']} مأموریت شماره {fault_id} را پذیرفت.", "fault", fault_id, event_key=f"mission_accepted:{fault_id}:{tech['id']}")
        connection.commit()
        return {"message": "Mission accepted", "fault_id": fault_id, "workflow_status": "IN_PROGRESS"}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.post("/faults/{fault_id}/unable", dependencies=[Depends(require_roles("technician"))])
def unable_fault(fault_id: int, data: FaultUnableRequest, current_user: dict = Depends(get_current_user)):
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        fault = connection.execute("SELECT * FROM fault_reports WHERE id = ?", (fault_id,)).fetchone()
        if fault is None:
            raise HTTPException(status_code=404, detail="Fault report not found")
        technician = connection.execute(
            "SELECT specialty, is_active FROM technicians WHERE id = ?",
            (current_user["technician_id"],)
        ).fetchone()
        if technician is None or not technician["is_active"]:
            raise HTTPException(status_code=403, detail="حساب تعمیرکار فعال نیست.")
        if fault["service_company_id"] != current_user.get("service_company_id"):
            raise HTTPException(status_code=404, detail="این مأموریت در محدوده شرکت شما نیست.")
        active = connection.execute("SELECT id FROM fault_assignments WHERE fault_id = ? AND technician_id = ? AND ended_at IS NULL", (fault_id, current_user["technician_id"])).fetchone()
        if active:
            if fault["workflow_status"] != "IN_PROGRESS":
                raise HTTPException(status_code=409, detail="این مأموریت در مرحله فعلی قابل توقف نیست.")
            connection.execute("UPDATE fault_assignments SET ended_at = CURRENT_TIMESTAMP, notes = COALESCE(notes, '') || ? WHERE id = ?", (" | عدم امکان انجام: " + data.reason.strip(), active["id"]))
            connection.execute("UPDATE fault_reports SET workflow_status = 'PUBLISHED', status = 'NEW' WHERE id = ?", (fault_id,))
            if fault["status"] != "NEW":
                connection.execute("""
                    INSERT INTO fault_status_history (fault_id, old_status, new_status, changed_at)
                    VALUES (?, ?, 'NEW', ?)
                """, (fault_id, fault["status"], iran_now()))
            connection.execute("""INSERT INTO fault_workflow_history (fault_id, actor_user_id, event_type, old_workflow_status, new_workflow_status, reason) VALUES (?, ?, 'TECHNICIAN_UNABLE', 'IN_PROGRESS', 'PUBLISHED', ?)""", (fault_id, current_user["id"], data.reason.strip()))
        elif fault["workflow_status"] == "PUBLISHED":
            already_declined = connection.execute("""
                SELECT 1 FROM fault_workflow_history
                WHERE fault_id = ? AND actor_user_id = ?
                  AND event_type IN ('TECHNICIAN_UNABLE', 'TECHNICIAN_DECLINED')
                LIMIT 1
            """, (fault_id, current_user["id"])).fetchone()
            if already_declined:
                raise HTTPException(status_code=409, detail="قبلاً عدم امکان انجام این مأموریت را اعلام کرده‌اید.")
            connection.execute("""INSERT INTO fault_workflow_history (fault_id, actor_user_id, event_type, old_workflow_status, new_workflow_status, reason) VALUES (?, ?, 'TECHNICIAN_DECLINED', 'PUBLISHED', 'PUBLISHED', ?)""", (fault_id, current_user["id"], data.reason.strip()))
        else:
            raise HTTPException(status_code=409, detail="این مأموریت قابل اعلام عدم امکان نیست")
        create_notification(connection, "technician_unable", "عدم امکان انجام مأموریت", f"تعمیرکار اعلام کرد امکان انجام مأموریت {fault_id} را ندارد. دلیل: {data.reason.strip()}", "fault", fault_id, event_key=f"technician_unable:{fault_id}:{current_user['id']}")
        connection.commit()
        return {"message": "Unable status recorded", "fault_id": fault_id, "workflow_status": "PUBLISHED"}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.post("/faults/{fault_id}/confirm-completion", dependencies=[Depends(require_roles("station_manager"))])
def confirm_fault_completion(fault_id: int, decision: FaultDecision, current_user: dict = Depends(get_current_user)):
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        fault = connection.execute("SELECT * FROM fault_reports WHERE id = ?", (fault_id,)).fetchone()
        if fault is None:
            raise HTTPException(status_code=404, detail="Fault report not found")
        ensure_station_manager_access(connection, fault["station_id"], current_user)
        if fault["workflow_status"] != "WAITING_CONFIRMATION":
            raise HTTPException(status_code=409, detail="این خرابی هنوز آماده تأیید نهایی نیست")
        old_status = fault["status"] or "IN_PROGRESS"
        connection.execute("UPDATE fault_reports SET workflow_status = 'COMPLETED', status = 'COMPLETED' WHERE id = ?", (fault_id,))
        connection.execute("UPDATE fault_assignments SET ended_at = COALESCE(ended_at, CURRENT_TIMESTAMP) WHERE fault_id = ?", (fault_id,))
        connection.execute("""INSERT INTO fault_workflow_history (fault_id, actor_user_id, event_type, old_workflow_status, new_workflow_status, reason) VALUES (?, ?, 'MANAGER_CONFIRMED', 'WAITING_CONFIRMATION', 'COMPLETED', ?)""", (fault_id, current_user["id"], decision.reason))
        connection.execute("INSERT INTO fault_status_history (fault_id, old_status, new_status, changed_at) VALUES (?, ?, 'COMPLETED', ?)", (fault_id, old_status, iran_now()))
        create_notification(connection, "fault_completed", "تعمیر تأیید نهایی شد", f"تعمیر خرابی شماره {fault_id} توسط مدیر جایگاه تأیید شد.", "fault", fault_id, event_key=f"fault_completed:{fault_id}")
        connection.commit()
        return {"message": "Fault completion confirmed", "fault_id": fault_id, "workflow_status": "COMPLETED"}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()



@app.post("/faults/{fault_id}/reject-completion", dependencies=[Depends(require_roles("station_manager"))])
def reject_fault_completion(fault_id: int, decision: FaultDecision, current_user: dict = Depends(get_current_user)):
    """رد نتیجه تعمیر توسط مدیر جایگاه و ارسال درخواست برای تخصیص مجدد مدیر خدمات."""
    reason = (decision.reason or "").strip()
    if len(reason) < 3:
        raise HTTPException(status_code=422, detail="برای رد نتیجه تعمیر، ذکر دلیل الزامی است.")

    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        fault = connection.execute(
            "SELECT * FROM fault_reports WHERE id = ?", (fault_id,)
        ).fetchone()
        if fault is None:
            raise HTTPException(status_code=404, detail="Fault report not found")
        ensure_station_manager_access(connection, fault["station_id"], current_user)
        if fault["workflow_status"] != "WAITING_CONFIRMATION":
            raise HTTPException(status_code=409, detail="این درخواست در انتظار بررسی نتیجه تعمیر نیست.")

        active_assignment = connection.execute(
            "SELECT id, technician_id FROM fault_assignments WHERE fault_id = ? AND ended_at IS NULL",
            (fault_id,)
        ).fetchone()
        if active_assignment:
            connection.execute(
                "UPDATE fault_assignments SET ended_at = CURRENT_TIMESTAMP, notes = COALESCE(notes, '') || ? WHERE id = ?",
                (" | نتیجه تعمیر توسط مدیر جایگاه رد شد: " + reason, active_assignment["id"])
            )

        old_status = fault["status"] or "IN_PROGRESS"
        connection.execute(
            "UPDATE fault_reports SET workflow_status = 'REASSIGNMENT_REQUESTED', status = 'IN_PROGRESS' WHERE id = ?",
            (fault_id,)
        )
        if old_status != "IN_PROGRESS":
            connection.execute(
                "INSERT INTO fault_status_history (fault_id, old_status, new_status, changed_at) VALUES (?, ?, 'IN_PROGRESS', ?)",
                (fault_id, old_status, iran_now())
            )
        rejection_history = connection.execute("""
            INSERT INTO fault_workflow_history
            (fault_id, actor_user_id, event_type, old_workflow_status, new_workflow_status, reason)
            VALUES (?, ?, 'MANAGER_REJECTED_COMPLETION', 'WAITING_CONFIRMATION', 'REASSIGNMENT_REQUESTED', ?)
        """, (fault_id, current_user["id"], reason))
        create_notification(
            connection,
            "repair_result_rejected",
            "نتیجه تعمیر رد شد؛ تخصیص مجدد لازم است",
            f"مدیر جایگاه نتیجه تعمیر درخواست {fault_id} را رد کرد. دلیل: {reason} برای تخصیص تعمیرکار مجدد اقدام کنید.",
            "fault",
            fault_id,
            event_key=f"repair_result_rejected:{rejection_history.lastrowid}"
        )
        connection.commit()
        return {
            "message": "Repair result rejected; reassignment requested",
            "fault_id": fault_id,
            "workflow_status": "REASSIGNMENT_REQUESTED"
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.post("/faults/{fault_id}/submit-for-confirmation", dependencies=[Depends(require_roles("technician"))])
def submit_fault_for_confirmation(fault_id: int, decision: FaultDecision, current_user: dict = Depends(get_current_user)):
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        fault = connection.execute("SELECT * FROM fault_reports WHERE id = ?", (fault_id,)).fetchone()
        if fault is None:
            raise HTTPException(status_code=404, detail="Fault report not found")
        ensure_fault_access(connection, fault_id, current_user)
        if fault["workflow_status"] != "IN_PROGRESS":
            raise HTTPException(status_code=409, detail="این مأموریت در وضعیت قابل ارسال برای تأیید نیست")
        active_assignment = connection.execute("SELECT id FROM fault_assignments WHERE fault_id = ? AND technician_id = ? AND ended_at IS NULL", (fault_id, current_user["technician_id"])).fetchone()
        if active_assignment is None:
            raise HTTPException(status_code=403, detail="فقط تعمیرکار تخصیص‌یافته می‌تواند گزارش نهایی را ارسال کند.")
        action_exists = connection.execute("SELECT 1 FROM repair_actions WHERE fault_id = ? AND technician_id = ? LIMIT 1", (fault_id, current_user["technician_id"])).fetchone()
        if not action_exists:
            raise HTTPException(status_code=400, detail="ابتدا حداقل یک اقدام تعمیراتی و نتیجه آن را ثبت کنید")
        old_status = fault["status"] or "IN_PROGRESS"
        connection.execute("UPDATE fault_reports SET workflow_status = 'WAITING_CONFIRMATION', status = 'WAITING_CONFIRMATION' WHERE id = ?", (fault_id,))
        connection.execute("INSERT INTO fault_status_history (fault_id, old_status, new_status, changed_at) VALUES (?, ?, 'WAITING_CONFIRMATION', ?)", (fault_id, old_status, iran_now()))
        connection.execute("""INSERT INTO fault_workflow_history (fault_id, actor_user_id, event_type, old_workflow_status, new_workflow_status, reason) VALUES (?, ?, 'SUBMITTED_FOR_CONFIRMATION', 'IN_PROGRESS', 'WAITING_CONFIRMATION', ?)""", (fault_id, current_user["id"], decision.reason))
        create_notification(connection, "awaiting_station_confirmation", "تعمیر در انتظار تأیید جایگاه", f"تعمیرکار نتیجه مأموریت {fault_id} را ثبت کرد؛ لطفاً تأیید نهایی کنید.", "fault", fault_id, event_key=f"awaiting_station_confirmation:{fault_id}")
        connection.commit()
        return {"message": "Submitted for station confirmation", "fault_id": fault_id, "workflow_status": "WAITING_CONFIRMATION"}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

@app.get("/notifications", dependencies=[Depends(get_current_user)])
def get_notifications(
    unread_only: bool = False,
    read_only: bool = False,
    limit: int = 100,
    offset: int = 0,
    notification_type: str | None = None,
    current_user: dict = Depends(get_current_user)
):
    connection = get_connection()

    try:
        query = """
            SELECT
                n.id,
                n.notification_type,
                n.title,
                n.message,
                n.related_type,
                n.related_id,
                nr.is_read,
                nr.read_at,
                n.created_at
            FROM notification_recipients nr
            JOIN notifications n
                ON n.id = nr.notification_id
            WHERE nr.user_id = ?
        """

        params = [current_user["id"]]

        if unread_only and read_only:
            raise HTTPException(status_code=422, detail="فیلتر خوانده‌شده و خوانده‌نشده هم‌زمان قابل استفاده نیست.")
        if unread_only:
            query += " AND nr.is_read = 0"
        elif read_only:
            query += " AND nr.is_read = 1"
        if notification_type:
            query += " AND n.notification_type = ?"
            params.append(notification_type)

        query += """
            ORDER BY n.created_at DESC, n.id DESC
            LIMIT ? OFFSET ?
        """

        params.extend([max(1, min(limit, 200)), max(0, offset)])

        notifications = connection.execute(
            query,
            params
        ).fetchall()

        unread_count = connection.execute("""
            SELECT COUNT(*)
            FROM notification_recipients
            WHERE user_id = ?
              AND is_read = 0
        """, (current_user["id"],)).fetchone()[0]

        return {
            "total": len(notifications),
            "offset": max(0, offset),
            "limit": max(1, min(limit, 200)),
            "has_more": len(notifications) == max(1, min(limit, 200)),
            "unread_count": unread_count,
            "notifications": [
                dict(notification)
                for notification in notifications
            ]
        }

    finally:
        connection.close()


# علامت‌گذاری یک اعلان به‌عنوان خوانده‌شده
@app.patch("/notifications/{notification_id}/read", dependencies=[Depends(get_current_user)])
def mark_notification_as_read(
    notification_id: int,
    current_user: dict = Depends(get_current_user)
):
    connection = get_connection()

    try:
        notification = connection.execute("""
            SELECT id
            FROM notification_recipients
            WHERE notification_id = ?
              AND user_id = ?
        """, (
            notification_id,
            current_user["id"]
        )).fetchone()

        if notification is None:
            raise HTTPException(
                status_code=404,
                detail="اعلان موردنظر یافت نشد."
            )

        connection.execute("""
            UPDATE notification_recipients
            SET is_read = 1,
                read_at = ?
            WHERE notification_id = ?
              AND user_id = ?
        """, (
            iran_now(),
            notification_id,
            current_user["id"]
        ))

        connection.commit()

        return {
            "message": "اعلان با موفقیت خوانده شد.",
            "notification_id": notification_id
        }

    finally:
        connection.close()


# علامت‌گذاری تمام اعلان‌های کاربر به‌عنوان خوانده‌شده
@app.patch("/notifications/read-all", dependencies=[Depends(get_current_user)])
def mark_all_notifications_as_read(
    current_user: dict = Depends(get_current_user)
):
    connection = get_connection()

    try:
        connection.execute("""
            UPDATE notification_recipients
            SET is_read = 1,
                read_at = ?
            WHERE user_id = ?
              AND is_read = 0
        """, (
            iran_now(),
            current_user["id"]
        ))

        updated_count = connection.execute("""
            SELECT changes()
        """).fetchone()[0]

        connection.commit()

        return {
            "message": "تمام اعلان‌های خوانده‌نشده علامت‌گذاری شدند.",
            "updated_count": updated_count
        }

    finally:
        connection.close()


@app.on_event("startup")
def startup_maintenance_due_notifications():
    connection = get_connection()
    try:
        generate_maintenance_due_notifications(connection)
        connection.commit()
    except Exception:
        connection.rollback()
        # عدم توقف کل سامانه به‌دلیل خطای اعلان؛ جزئیات در اجرای سرور ثبت می‌شود.
        raise
    finally:
        connection.close()


from app import discounts
discounts.register(app, get_connection, get_current_user, ensure_subscription_account_access, require_platform_admin)
from app import payment_result
payment_result.register(app, get_connection, get_current_user, ensure_subscription_account_access)
discounts.register_history(app, get_connection, get_current_user, require_platform_admin)
from app import payment_admin
payment_admin.register(app, get_connection, get_current_user, require_platform_admin)

# بانک تجهیزات؛ پیش از نخستین اجرا از دیتابیس بکاپ بگیرید.
from app import equipment
equipment.register(app, get_connection, get_current_user, require_platform_admin, has_station_access, require_subscription_feature, create_notification)


def _sessions(con):
    con.execute("CREATE TABLE IF NOT EXISTS user_sessions(id INTEGER PRIMARY KEY, user_id INTEGER, login_at TEXT, logout_at TEXT)")


def _admin_only(user):
    if not user.get("is_platform_admin"):
        raise HTTPException(403, "فقط مدیر سامانه دسترسی دارد.")


_MANAGE = {"users": "users", "companies": "service_companies", "stations": "stations"}


@app.post("/auth/logout")
def record_logout(current_user: dict = Depends(get_current_user)):
    con = get_connection()
    try:
        _sessions(con)
        con.execute("UPDATE user_sessions SET logout_at=? WHERE id=(SELECT MAX(id) FROM user_sessions WHERE user_id=?)", (iran_now(), current_user["id"]))
        con.commit()
        return {"ok": True}
    finally:
        con.close()


@app.get("/admin/manage/{kind}")
def manage_list(kind: str, current_user: dict = Depends(get_current_user)):
    _admin_only(current_user)
    if kind not in _MANAGE:
        raise HTTPException(404, "یافت نشد")
    con = get_connection()
    try:
        _sessions(con)
        sql = {
            "users": "SELECT u.id, u.full_name AS name, u.is_active, u.created_at, s.login_at, s.logout_at FROM users u LEFT JOIN user_sessions s ON s.id=(SELECT MAX(id) FROM user_sessions WHERE user_id=u.id) ORDER BY u.id",
            "companies": "SELECT id, company_name AS name, is_active FROM service_companies ORDER BY id",
            "stations": "SELECT id, station_name AS name, is_active FROM stations ORDER BY id DESC",
        }[kind]
        return {"items": [dict(r) for r in con.execute(sql)]}
    finally:
        con.close()


@app.patch("/admin/manage/{kind}/{item_id}")
def manage_toggle(kind: str, item_id: int, is_active: bool, current_user: dict = Depends(get_current_user)):
    _admin_only(current_user)
    if kind not in _MANAGE or (kind == "users" and item_id == current_user["id"]):
        raise HTTPException(409, "این عملیات مجاز نیست.")
    con = get_connection()
    try:
        extra = ", token_version = token_version + 1" if kind == "users" else ""
        con.execute(f"UPDATE {_MANAGE[kind]} SET is_active=?{extra} WHERE id=?", (int(is_active), item_id))
        con.commit()
        return {"ok": True}
    finally:
        con.close()


@app.delete("/admin/manage/{kind}/{item_id}")
def manage_delete(kind: str, item_id: int, current_user: dict = Depends(get_current_user)):
    _admin_only(current_user)
    if kind not in _MANAGE or (kind == "users" and item_id == current_user["id"]):
        raise HTTPException(409, "این عملیات مجاز نیست.")
    con = get_connection()
    refused = HTTPException(409, "این مورد سابقه یا اطلاعات وابسته دارد؛ به‌جای حذف، آن را غیرفعال کنید.")
    try:
        if kind == "stations":
            row = con.execute("SELECT station_id FROM stations WHERE id=?", (item_id,)).fetchone()
            for table in ("fault_reports", "user_stations", "station_assets", "station_service_contracts"):
                if row and con.execute(f"SELECT 1 FROM {table} WHERE station_id=?", (row["station_id"],)).fetchone():
                    raise refused
        con.execute(f"DELETE FROM {_MANAGE[kind]} WHERE id=?", (item_id,))
        con.commit()
        return {"ok": True}
    except sqlite3.IntegrityError:
        raise refused
    finally:
        con.close()


@app.get("/technician/accept-log")
def technician_accept_log(current_user: dict = Depends(require_roles("technician"))):
    con = get_connection()
    try:
        rows = con.execute("SELECT fault_id, created_at FROM fault_workflow_history WHERE actor_user_id=? AND event_type='ACCEPTED' ORDER BY id DESC", (current_user["id"],))
        return {"items": [dict(r) for r in rows]}
    finally:
        con.close()


@app.get("/station/fault-analysis", dependencies=[Depends(require_subscription_feature("advanced_analytics"))])
def station_fault_analysis(current_user: dict = Depends(require_roles("station_manager"))):
    con = get_connection()
    try:
        rows = con.execute("SELECT f.equipment_type AS name, COUNT(*) AS total FROM fault_reports f JOIN user_stations us ON us.station_id=f.station_id WHERE us.user_id=? GROUP BY f.equipment_type ORDER BY total DESC LIMIT 10", (current_user["id"],))
        return {"items": [dict(r) for r in rows]}
    finally:
        con.close()
