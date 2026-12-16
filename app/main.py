
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from datetime import datetime, timedelta
import calendar
from pathlib import Path
from fastapi.responses import FileResponse, RedirectResponse
from typing import Literal
from .database import get_connection
from zoneinfo import ZoneInfo
from fastapi.staticfiles import StaticFiles
import jwt
import re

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
                if specialty_matches(tech_user["specialty"], fault_info["equipment_type"]):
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
    recipient_user_ids: list[int] | None = None
):
    cursor = connection.execute("""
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


    
# =========================================================
# ایجاد و بررسی ساختار دیتابیس
# =========================================================



def generate_maintenance_due_notifications(connection):
    """ثبت یک اعلان برای هر برنامه در روز سررسید یا پس از آن؛ بدون اعلان تکراری."""
    today = datetime.now().date().isoformat()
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
            plan["id"]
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
                source TEXT
            )
        """)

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

        # ساختار چندشرکتی سوخت‌یار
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
            CREATE INDEX IF NOT EXISTS idx_subscriptions_account
            ON subscriptions(account_type, account_id, status)
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_invoices_status_due
            ON invoices(status, due_date)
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
                VALUES ('شرکت خدماتی سوخت‌یار', NULL, NULL)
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


class SubscriptionPlanUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    duration_days: int | None = Field(default=None, gt=0, le=3660)
    price_amount: int | None = Field(default=None, ge=0)
    description: str | None = None
    is_active: bool | None = None


class SubscriptionCreate(BaseModel):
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
            (data.username.strip(),)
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
                "technician_id": user["technician_id"]
            }
        }

    finally:
        connection.close()


@app.get("/auth/me", dependencies=[Depends(get_current_user)])
def get_my_profile(
    current_user: dict = Depends(get_current_user)
):
    return current_user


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
        raise HTTPException(status_code=403, detail="این عملیات فقط برای مدیر کل سوخت‌یار مجاز است.")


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
        start_date = data.start_date or datetime.now().date().isoformat()
        try:
            parsed_start_date = datetime.strptime(start_date, "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="تاریخ شروع باید با قالب YYYY-MM-DD باشد.")
        if parsed_start_date > datetime.now().date():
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
    return [row["id"] for row in rows]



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
    issue_date = datetime.now().date()
    due_date = issue_date + timedelta(days=7)
    cursor = connection.execute("""
        INSERT INTO invoices (
            subscription_id, invoice_number, amount, currency, status,
            issue_date, due_date, coverage_start_date, coverage_end_date, notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        subscription_id, f"TMP-{datetime.now().strftime('%Y%m%d%H%M%S%f')}", int(plan_row["price_amount"]),
        plan_row["currency"], "UNPAID", issue_date.isoformat(),
        due_date.isoformat(), start_date.isoformat(), end_date.isoformat(), notes
    ))
    invoice_id = cursor.lastrowid
    invoice_number = f"SY-{issue_date.strftime('%Y%m%d')}-{invoice_id:06d}"
    status = "PAID" if int(plan_row["price_amount"]) == 0 else "UNPAID"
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
    today = datetime.now().date().isoformat()
    connection.execute("""
        UPDATE subscriptions
        SET status = 'EXPIRED'
        WHERE status = 'ACTIVE' AND end_date < ?
    """, (today,))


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
    connection = get_connection()
    try:
        cursor = connection.execute("""
            INSERT INTO subscription_plans
            (name, account_type, billing_cycle, duration_days, price_amount, currency, description, is_active)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (data.name.strip(), data.account_type, data.billing_cycle, data.duration_days,
              data.price_amount, data.currency.upper(), data.description, int(data.is_active)))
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
    allowed = {"name", "duration_days", "price_amount", "description", "is_active"}
    if set(fields) - allowed:
        raise HTTPException(status_code=400, detail="فیلد نامعتبر است.")
    connection = get_connection()
    try:
        exists = connection.execute("SELECT id FROM subscription_plans WHERE id = ?", (plan_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="پلن پیدا نشد.")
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
            start_date = datetime.strptime(data.start_date, "%Y-%m-%d").date() if data.start_date else datetime.now().date()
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
        create_notification(
            connection, "subscription_created", "اشتراک جدید ثبت شد",
            f"برای حساب {account_id} اشتراک ثبت و صورتحساب صادر شد.",
            "subscription", subscription_id,
            get_subscription_recipient_ids(connection, data.account_type, account_id)
        )
        connection.execute("""
            INSERT INTO subscription_history(subscription_id, actor_user_id, event_type, details)
            VALUES (?, ?, 'CREATED', ?)
        """, (subscription_id, current_user["id"], "ایجاد اشتراک و صدور صورتحساب"))
        connection.commit()
        return {"message": "اشتراک ثبت شد.", "subscription_id": subscription_id, "invoice_id": invoice_id,
                "status": "ACTIVE" if int(plan["price_amount"]) == 0 else "PENDING",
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
            SELECT s.*, p.name AS plan_name, p.billing_cycle, p.price_amount, p.currency,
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
        today = datetime.now().date()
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
            get_subscription_recipient_ids(connection, account["account_type"], account["account_id"])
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
            get_subscription_recipient_ids(connection, account["account_type"], account["account_id"])
        )
        connection.commit()
        return {"message": "پرداخت دستی ثبت شد و اشتراک فعال گردید."}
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
            "paid_invoice_total": connection.execute("SELECT COALESCE(SUM(amount),0) FROM invoices WHERE status = 'PAID'").fetchone()[0]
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
        assigned = connection.execute("""
            SELECT 1 FROM fault_assignments
            WHERE fault_id = ? AND technician_id = ?
              AND ended_at IS NULL
        """, (fault_id, current_user["technician_id"])).fetchone()
        if not assigned:
            raise HTTPException(status_code=404, detail="Fault report not found")
        return fault
    raise HTTPException(status_code=403, detail="Access denied")


def ensure_station_manager_access(connection, station_id: str, current_user: dict):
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
        if current_user["role"] == "service_manager":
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

        connection.execute("""
            INSERT INTO user_stations (user_id, station_id)
            VALUES (?, ?)
        """, (
            current_user["id"],
            station.station_id
        ))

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
    current_user: dict = Depends(require_roles("station_operator"))
):
    connection = get_connection()
    try:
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
        safety_risk = bool(
            report.is_safety_risk or "خطر ایمنی" in priority_reason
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
            related_id=fault_id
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
            "is_safety_risk": safety_risk,
            "created_at": created_at
        }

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
                fa.technician_id AS assigned_technician_id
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
            faults = []
            for f in all_faults:
                if f.get("service_company_id") != technician_company_id:
                    continue
                is_assigned = f["assigned_technician_id"] == current_user["technician_id"]
                is_open_match = (f.get("workflow_status") == "PUBLISHED" and f["assigned_technician_id"] is None and f["id"] not in declined_ids and specialty_matches(specialty, f["equipment_type"]))
                if is_assigned or is_open_match:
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

        return {
            "fault_id": fault_id,
            "history": [dict(row) for row in history],
            "workflow_history": workflow_history_data
        }

    finally:
        connection.close()




# =========================================================
# مدیریت تعمیرکاران
# =========================================================

# ثبت تعمیرکار - فقط مدیر شرکت خدماتی
@app.post("/technicians", dependencies=[Depends(get_current_user)])
def create_technician(
    technician: TechnicianCreate,
    current_user: dict = Depends(
        require_roles("service_manager")
    )
):
    connection = get_connection()

    try:
        cursor = connection.execute("""
            INSERT INTO technicians (
                full_name,
                phone,
                specialty,
                service_company_id
            )
            VALUES (?, ?, ?, ?)
        """, (
            technician.full_name.strip(),
            technician.phone,
            technician.specialty,
            current_user.get("service_company_id")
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


# مشاهده فهرست تعمیرکاران - فقط مدیر شرکت خدماتی
@app.get("/technicians", dependencies=[Depends(get_current_user)])
def get_technicians(
    current_user: dict = Depends(
        require_roles("service_manager")
    )
):
    connection = get_connection()

    try:
        if current_user.get("is_platform_admin"):
            technicians = connection.execute("SELECT * FROM technicians ORDER BY id DESC").fetchall()
        else:
            technicians = connection.execute("""
                SELECT * FROM technicians
                WHERE service_company_id = ?
                ORDER BY id DESC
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
@app.put("/technicians/{technician_id}", dependencies=[Depends(get_current_user)])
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


# غیرفعال‌سازی تعمیرکار و حساب کاربری مرتبط
@app.patch("/technicians/{technician_id}/deactivate", dependencies=[Depends(get_current_user)])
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
@app.patch("/technicians/{technician_id}/activate", dependencies=[Depends(get_current_user)])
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
        if active_elsewhere:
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
    current_user: dict = Depends(require_roles("technician"))
):
    connection = get_connection()

    try:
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
            fault_id
        )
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

@app.get("/reports/summary", dependencies=[Depends(require_roles("service_manager"))])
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


@app.get("/reports/stations", dependencies=[Depends(require_roles("service_manager"))])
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


@app.get("/reports/technicians", dependencies=[Depends(require_roles("service_manager"))])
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

@app.get("/reports/fault-trend", dependencies=[Depends(require_roles("service_manager"))])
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


@app.get("/reports/equipment", dependencies=[Depends(require_roles("service_manager"))])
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

@app.post("/maintenance/plans", status_code=201, dependencies=[Depends(require_roles("service_manager", "station_manager"))])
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
            cursor.lastrowid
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
@app.get("/maintenance/plans", dependencies=[Depends(require_roles("service_manager", "station_manager"))])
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
@app.get("/maintenance/plans/{plan_id}", dependencies=[Depends(require_roles("service_manager", "station_manager"))])
def get_maintenance_plan(plan_id: int, current_user: dict = Depends(get_current_user)):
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
        if current_user["role"] in ("station_manager", "service_manager") and not has_station_access(connection, plan["station_id"], current_user):
            raise HTTPException(status_code=404, detail="Maintenance plan not found")

        return dict(plan)

    finally:
        connection.close()



# ویرایش برنامه سرویس
@app.put("/maintenance/plans/{plan_id}", dependencies=[Depends(require_roles("service_manager", "station_manager"))])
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
@app.patch("/maintenance/plans/{plan_id}/deactivate", dependencies=[Depends(require_roles("service_manager", "station_manager"))])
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

@app.post("/maintenance/plans/{plan_id}/records", status_code=201, dependencies=[Depends(require_roles("service_manager", "station_manager"))])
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
@app.get("/maintenance/plans/{plan_id}/records", dependencies=[Depends(require_roles("service_manager", "station_manager"))])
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

@app.get("/maintenance/statistics", dependencies=[Depends(require_roles("service_manager", "station_manager"))])
def get_maintenance_statistics(current_user: dict = Depends(get_current_user)):
    connection = get_connection()
    try:
        generate_maintenance_due_notifications(connection)
        connection.commit()
        today_str = datetime.now().date().isoformat()
        next_week = (datetime.now().date() + timedelta(days=7)).isoformat()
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
        connection.execute("""INSERT INTO fault_workflow_history (fault_id, actor_user_id, event_type, old_workflow_status, new_workflow_status, reason) VALUES (?, ?, 'CANCELLED', ?, 'CANCELLED', ?)""", (fault_id, current_user["id"], fault["workflow_status"], data.reason.strip()))
        create_notification(connection, "fault_cancelled", "درخواست خرابی لغو شد", f"درخواست خرابی {fault_id} لغو شد. دلیل: {data.reason.strip()}", "fault", fault_id)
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
        create_notification(connection, "fault_approved", "درخواست خرابی تأیید شد", f"درخواست خرابی شماره {fault_id} تأیید و برای تعمیرکاران واجد تخصص منتشر شد.", "fault", fault_id)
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
        create_notification(connection, "fault_rejected", "درخواست خرابی رد شد", f"درخواست خرابی شماره {fault_id} رد شد. دلیل: {decision.reason.strip()}", "fault", fault_id)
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
        if not specialty_matches(tech["specialty"], fault["equipment_type"]):
            raise HTTPException(status_code=403, detail="تخصص شما با این مأموریت مطابقت ندارد")
        active_elsewhere = connection.execute("""
            SELECT fault_id
            FROM fault_assignments
            WHERE technician_id = ?
              AND ended_at IS NULL
            LIMIT 1
        """, (tech["id"],)).fetchone()
        if active_elsewhere:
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
        create_notification(connection, "mission_accepted", "مأموریت پذیرفته شد", f"تعمیرکار {tech['full_name']} مأموریت شماره {fault_id} را پذیرفت.", "fault", fault_id)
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
        if not specialty_matches(technician["specialty"], fault["equipment_type"]):
            raise HTTPException(status_code=403, detail="این مأموریت با تخصص شما مطابقت ندارد.")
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
        create_notification(connection, "technician_unable", "عدم امکان انجام مأموریت", f"تعمیرکار اعلام کرد امکان انجام مأموریت {fault_id} را ندارد. دلیل: {data.reason.strip()}", "fault", fault_id)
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
        connection.execute("UPDATE fault_reports SET workflow_status = 'COMPLETED', status = 'COMPLETED' WHERE id = ?", (fault_id,))
        connection.execute("UPDATE fault_assignments SET ended_at = COALESCE(ended_at, CURRENT_TIMESTAMP) WHERE fault_id = ?", (fault_id,))
        connection.execute("""INSERT INTO fault_workflow_history (fault_id, actor_user_id, event_type, old_workflow_status, new_workflow_status, reason) VALUES (?, ?, 'MANAGER_CONFIRMED', 'WAITING_CONFIRMATION', 'COMPLETED', ?)""", (fault_id, current_user["id"], decision.reason))
        connection.execute("INSERT INTO fault_status_history (fault_id, old_status, new_status, changed_at) VALUES (?, 'IN_PROGRESS', 'COMPLETED', ?)", (fault_id, iran_now()))
        create_notification(connection, "fault_completed", "تعمیر تأیید نهایی شد", f"تعمیر خرابی شماره {fault_id} توسط مدیر جایگاه تأیید شد.", "fault", fault_id)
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

        connection.execute(
            "UPDATE fault_reports SET workflow_status = 'REASSIGNMENT_REQUESTED' WHERE id = ?",
            (fault_id,)
        )
        connection.execute("""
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
            fault_id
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
        action_exists = connection.execute("SELECT 1 FROM repair_actions WHERE fault_id = ? AND technician_id = ? LIMIT 1", (fault_id, current_user["technician_id"])).fetchone()
        if not action_exists:
            raise HTTPException(status_code=400, detail="ابتدا حداقل یک اقدام تعمیراتی و نتیجه آن را ثبت کنید")
        connection.execute("UPDATE fault_reports SET workflow_status = 'WAITING_CONFIRMATION' WHERE id = ?", (fault_id,))
        connection.execute("""INSERT INTO fault_workflow_history (fault_id, actor_user_id, event_type, old_workflow_status, new_workflow_status, reason) VALUES (?, ?, 'SUBMITTED_FOR_CONFIRMATION', 'IN_PROGRESS', 'WAITING_CONFIRMATION', ?)""", (fault_id, current_user["id"], decision.reason))
        create_notification(connection, "awaiting_station_confirmation", "تعمیر در انتظار تأیید جایگاه", f"تعمیرکار نتیجه مأموریت {fault_id} را ثبت کرد؛ لطفاً تأیید نهایی کنید.", "fault", fault_id)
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
    limit: int = 100,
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

        if unread_only:
            query += " AND nr.is_read = 0"

        query += """
            ORDER BY n.created_at DESC, n.id DESC
            LIMIT ?
        """

        params.append(max(1, min(limit, 500)))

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
