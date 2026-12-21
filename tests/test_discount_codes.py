from test_subscription_entitlements import _admin_headers


def test_discount_code_flow(client, world):
    admin, mgr = _admin_headers(client), world.headers("mgr")
    plan = client.post("/subscription/plans", headers=admin, json={
        "name": "Pro D", "account_type": "station", "billing_cycle": "monthly", "duration_days": 30,
        "price_amount": 100000, "currency": "IRR", "tier_code": "pro", "station_limit": 5}).json()["plan_id"]
    assert client.post("/admin/discount-codes", headers=mgr, json={"kind": "percent", "value": 20}).status_code == 403
    code = client.post("/admin/discount-codes", headers=admin, json={"kind": "percent", "value": 20}).json()["code"]
    body = {"account_type": "station", "account_id": "S1", "plan_id": plan}
    quote = client.post("/subscriptions/quote", headers=mgr, json=body | {"code": code})
    assert quote.status_code == 200 and quote.json()["final"] == 80000, quote.text
    created = client.post("/subscriptions", headers=mgr, json=body | {"discount_code": code})
    assert created.status_code == 201, created.text
    invoice = client.get(f"/invoices/{created.json()['invoice_id']}/result", headers=mgr).json()
    assert invoice["amount"] == 80000 and invoice["status"] == "UNPAID"
    row = client.get("/admin/discount-codes", headers=admin).json()[0]
    history = client.get(f"/admin/discount-codes/{row['id']}/redemptions", headers=admin).json()
    assert row["uses"] == 1 and history[0]["final"] == 80000


def test_payment_log_is_admin_only(client, world):
    admin = _admin_headers(client)
    assert client.get("/admin/payments", headers=world.headers("mgr")).status_code == 403
    response = client.get("/admin/payments", headers=admin)
    assert response.status_code == 200, response.text
