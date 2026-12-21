"""درگاه شبیه‌سازی شده است؛ هیچ درخواستی به زرین‌پال فرستاده نمی‌شود."""
import app.main as main
from app.database import get_connection
from app.security import hash_password
from conftest import PASSWORD, _insert
from test_subscription_entitlements import _admin_headers


def _setup(client, world, monkeypatch, verify_code=100):
    calls = []

    def gateway(url, payload):
        if url.endswith("request.json"):
            return {"data": {"code": 100, "authority": "A-TEST"}}
        calls.append(payload)
        return {"data": {"code": verify_code, "ref_id": 777}}

    monkeypatch.setattr(main, "zarinpal_post", gateway)
    monkeypatch.setenv("ZARINPAL_MERCHANT_ID", "00000000-0000-0000-0000-000000000000")
    monkeypatch.setenv("ZARINPAL_SANDBOX", "true")
    admin, mgr = _admin_headers(client), world.headers("mgr")
    plan = client.post("/subscription/plans", headers=admin, json={
        "name": "Pro Z", "account_type": "station", "billing_cycle": "monthly", "duration_days": 30,
        "price_amount": 100000, "currency": "IRR", "tier_code": "pro", "station_limit": 5}).json()["plan_id"]
    invoice = client.post("/subscriptions", headers=mgr, json={
        "account_type": "station", "account_id": "S1", "plan_id": plan}).json()["invoice_id"]
    return mgr, invoice, calls


def _callback(client, status):
    return client.get(f"/payments/zarinpal/callback?Authority=A-TEST&Status={status}", follow_redirects=False).headers["location"]


def _result(client, mgr, invoice):
    return client.get(f"/invoices/{invoice}/result", headers=mgr).json()


def test_success_and_duplicate_callback(client, world, monkeypatch):
    mgr, invoice, calls = _setup(client, world, monkeypatch)
    assert client.post(f"/invoices/{invoice}/pay", headers=mgr, json={}).status_code == 200
    assert "payment=success" in _callback(client, "OK")
    assert "payment=success" in _callback(client, "OK")
    assert len(calls) == 1 and calls[0]["amount"] == 100000
    result = _result(client, mgr, invoice)
    assert result["status"] == "PAID" and result["subscription_status"] == "ACTIVE"
    assert result["payment_reference"] == "777"
    assert client.post(f"/invoices/{invoice}/pay", headers=mgr, json={}).status_code == 409


def test_cancel_and_failed_verify_do_not_activate(client, world, monkeypatch):
    mgr, invoice, calls = _setup(client, world, monkeypatch, verify_code=-51)
    client.post(f"/invoices/{invoice}/pay", headers=mgr, json={})
    assert "payment=cancelled" in _callback(client, "NOK")
    assert not calls
    assert "payment=failed" in _callback(client, "OK")
    result = _result(client, mgr, invoice)
    assert result["status"] == "UNPAID" and result["subscription_status"] == "PENDING"


def test_other_station_manager_cannot_pay_or_view(client, world, monkeypatch):
    _, invoice, _ = _setup(client, world, monkeypatch)
    con = get_connection()
    _insert(con, "stations", station_id="S9", station_name="other")
    other = _insert(con, "users", username="mgr2", password_hash=hash_password(PASSWORD), full_name="mgr2",
                    role="station_manager", created_at="2026-01-01")
    _insert(con, "user_stations", user_id=other, station_id="S9")
    con.commit()
    con.close()
    headers = world.headers("mgr2")
    assert client.post(f"/invoices/{invoice}/pay", headers=headers, json={}).status_code == 403
    assert client.get(f"/invoices/{invoice}/result", headers=headers).status_code == 403
