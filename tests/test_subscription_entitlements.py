from app.database import get_connection
from app.security import hash_password


def _admin_headers(client):
    con = get_connection()
    con.execute(
        "INSERT INTO users(username,password_hash,full_name,role,is_active,token_version,created_at,is_platform_admin) VALUES(?,?,?,?,1,0,?,1)",
        ("platform-admin", hash_password("AdminPass123!"), "Platform Admin", "service_manager", "2026-01-01"),
    )
    con.commit(); con.close()
    result = client.post("/auth/login", json={"username":"platform-admin", "password":"AdminPass123!"})
    assert result.status_code == 200
    return {"Authorization": "Bearer " + result.json()["access_token"]}


def test_admin_can_create_and_redeem_single_use_pro_code(client, world):
    admin = _admin_headers(client)
    plan = client.post("/subscription/plans", headers=admin, json={
        "name":"Pro Station", "account_type":"station", "billing_cycle":"monthly",
        "duration_days":30, "price_amount":2900000, "currency":"IRR", "tier_code":"pro", "station_limit":5,
        "is_active":True
    })
    assert plan.status_code == 201, plan.text
    code_response = client.post("/admin/subscription-codes", headers=admin, json={
        "account_type":"station", "account_id":"S1", "plan_id":plan.json()["plan_id"], "expires_in_days":7
    })
    assert code_response.status_code == 201, code_response.text
    code = code_response.json()["code"]
    manager = world.headers("mgr")
    redeemed = client.post("/subscriptions/redeem-code", headers=manager, json={"code":code})
    assert redeemed.status_code == 200, redeemed.text
    assert redeemed.json()["tier_code"] == "pro"
    # Pro entitlement unlocks preventive maintenance through the API (not only the UI).
    maintenance = client.get("/maintenance/plans", headers=manager)
    assert maintenance.status_code == 200, maintenance.text
    # Pro station allowance is enforced server-side and permits adding another station.
    added = client.post("/stations", headers=manager, json={"station_id":"S2", "station_name":"second station"})
    assert added.status_code == 201, added.text
    second_use = client.post("/subscriptions/redeem-code", headers=manager, json={"code":code})
    assert second_use.status_code == 400


def test_free_tier_is_blocked_from_maintenance_but_admin_bypasses(client, world):
    manager = world.headers("mgr")
    # A free account cannot use the paid preventive-maintenance module.
    response = client.get("/maintenance/plans", headers=manager)
    assert response.status_code == 402, response.text
    # Free plan allows the existing single station but blocks adding another one.
    add_station = client.post("/stations", headers=manager, json={"station_id":"S2", "station_name":"second station"})
    assert add_station.status_code == 402, add_station.text
    admin = _admin_headers(client)
    # Platform administrator bypasses subscription entitlements and role restrictions.
    response = client.get("/stations", headers=admin)
    assert response.status_code == 200, response.text


def test_platform_admin_can_add_station_without_becoming_station_manager(client):
    admin = _admin_headers(client)
    response = client.post("/stations", headers=admin, json={
        "station_id":"ADMIN-ST-1", "station_name":"Admin created station"
    })
    assert response.status_code == 201, response.text
    con = get_connection()
    linked = con.execute("SELECT 1 FROM user_stations WHERE station_id='ADMIN-ST-1'").fetchone()
    con.close()
    assert linked is None


def test_admin_can_manually_activate_and_deactivate_subscription(client, world):
    admin = _admin_headers(client)
    plan = client.post("/subscription/plans", headers=admin, json={
        "name":"Pro Manual", "account_type":"station", "billing_cycle":"monthly",
        "duration_days":30, "price_amount":1000, "currency":"IRR", "tier_code":"pro", "station_limit":5
    })
    assert plan.status_code == 201, plan.text
    manager = world.headers("mgr")
    created = client.post("/subscriptions", headers=manager, json={
        "account_type":"station", "account_id":"S1", "plan_id":plan.json()["plan_id"]
    })
    assert created.status_code == 201, created.text
    sub_id = created.json()["subscription_id"]
    assert client.get("/maintenance/plans", headers=manager).status_code == 402
    activated = client.patch(f"/admin/subscriptions/{sub_id}/activate", headers=admin, json={"notes":"QA activation"})
    assert activated.status_code == 200, activated.text
    assert client.get("/maintenance/plans", headers=manager).status_code == 200
    deactivated = client.patch(f"/admin/subscriptions/{sub_id}/deactivate", headers=admin, json={"notes":"QA deactivation"})
    assert deactivated.status_code == 200, deactivated.text
    assert client.get("/maintenance/plans", headers=manager).status_code == 402


def test_admin_can_revoke_unused_activation_code(client, world):
    admin = _admin_headers(client)
    plan = client.post("/subscription/plans", headers=admin, json={
        "name":"Pro Revocable", "account_type":"station", "billing_cycle":"monthly",
        "duration_days":30, "price_amount":500, "currency":"IRR", "tier_code":"pro", "station_limit":5
    })
    assert plan.status_code == 201
    issued = client.post("/admin/subscription-codes", headers=admin, json={
        "account_type":"station", "account_id":"S1", "plan_id":plan.json()["plan_id"]
    })
    assert issued.status_code == 201
    listing = client.get("/admin/subscription-codes", headers=admin)
    assert listing.status_code == 200
    code_id = listing.json()["codes"][0]["id"]
    revoked = client.patch(f"/admin/subscription-codes/{code_id}/revoke", headers=admin, json={})
    assert revoked.status_code == 200
    redeem = client.post("/subscriptions/redeem-code", headers=world.headers("mgr"), json={"code":issued.json()["code"]})
    assert redeem.status_code == 400
