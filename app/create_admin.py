
from getpass import getpass
from datetime import datetime
from zoneinfo import ZoneInfo

from .database import get_connection
from .security import hash_password


def create_admin():
    print("=== Create SookhtYar Service Manager ===")

    username = input("Username: ").strip()
    full_name = input("Full name: ").strip()
    password = getpass("Password: ")
    confirm_password = getpass("Confirm password: ")

    if not username or not full_name:
        print("Username and full name are required.")
        return

    if len(password) < 8:
        print("Password must be at least 8 characters.")
        return

    if password != confirm_password:
        print("Passwords do not match.")
        return

    connection = get_connection()

    try:
        existing = connection.execute(
            "SELECT id FROM users WHERE username = ?",
            (username,)
        ).fetchone()

        if existing:
            print("This username already exists.")
            return

        password_hash = hash_password(password)

        created_at = datetime.now(
            ZoneInfo("Asia/Tehran")
        ).isoformat()

        user_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(users)").fetchall()
        }

        if "service_company_id" in user_columns and "is_platform_admin" in user_columns:
            company = connection.execute(
                "SELECT id FROM service_companies ORDER BY id LIMIT 1"
            ).fetchone()
            company_id = company["id"] if company else None
            has_platform_admin = connection.execute(
                "SELECT 1 FROM users WHERE is_platform_admin = 1 LIMIT 1"
            ).fetchone()

            connection.execute(
                """
                INSERT INTO users (
                    username, password_hash, full_name, role,
                    technician_id, is_active, token_version, created_at,
                    service_company_id, is_platform_admin
                )
                VALUES (?, ?, ?, 'service_manager', NULL, 1, 0, ?, ?, ?)
                """,
                (
                    username, password_hash, full_name, created_at,
                    company_id, 0 if has_platform_admin else 1
                )
            )
        else:
            connection.execute(
                """
                INSERT INTO users (
                    username, password_hash, full_name, role,
                    technician_id, is_active, created_at
                )
                VALUES (?, ?, ?, 'service_manager', NULL, 1, ?)
                """,
                (username, password_hash, full_name, created_at)
            )

        connection.commit()
        print("Service manager account created successfully!")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    create_admin()
