import os
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("SOOKHTYAR_SECRET_KEY", "test-only-secret-key-0123456789-abcdefgh")

import app.database as database  # noqa: E402

# Never touch the real database: redirect before app.main builds the schema.
database.DATABASE_PATH = Path(tempfile.mkdtemp()) / "test.db"

from fastapi.testclient import TestClient  # noqa: E402
import app.main as main  # noqa: E402
from app.security import hash_password  # noqa: E402

PASSWORD = "OldPass123!"
PHONE = "09120000001"


def _insert(con, table, **values):
    columns = ",".join(values)
    marks = ",".join("?" * len(values))
    return con.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", tuple(values.values())).lastrowid


@pytest.fixture
def env(monkeypatch):
    for name in ("SOOKHTYAR_SMS_ENABLED", "SOOKHTYAR_PASSWORD_RESET_ENABLED", "OTP_DEV_MODE"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


@pytest.fixture
def client(env):
    database.DATABASE_PATH = Path(tempfile.mkdtemp()) / "test.db"
    main.initialize_database()
    with TestClient(main.app) as test_client:
        yield test_client


@pytest.fixture
def world(client):
    """One station, its operator and manager, and one technician."""
    con = database.get_connection()
    company = _insert(con, "service_companies", company_name="test-co")
    _insert(con, "stations", station_id="S1", station_name="test station")
    _insert(con, "station_service_contracts", station_id="S1", service_company_id=company,
            start_date="2026-01-01", status="ACTIVE")
    tech = _insert(con, "technicians", full_name="tech", phone=PHONE, specialty="نازل",
                   service_company_id=company)
    hashed = hash_password(PASSWORD)
    ids = {}
    for role, name in (("station_operator", "op"), ("station_manager", "mgr"), ("technician", "tech")):
        ids[name] = _insert(con, "users", username=name, password_hash=hashed, full_name=name, role=role, created_at="2026-01-01",
                            technician_id=tech if role == "technician" else None,
                            service_company_id=company if role == "technician" else None)
    for name in ("op", "mgr"):
        _insert(con, "user_stations", user_id=ids[name], station_id="S1")
    con.commit()
    con.close()

    def login(username, password=PASSWORD):
        return client.post("/auth/login", json={"username": username, "password": password})

    def headers(username):
        return {"Authorization": "Bearer " + login(username).json()["access_token"]}

    return type("World", (), {"login": staticmethod(login), "headers": staticmethod(headers), "tech_id": tech})
