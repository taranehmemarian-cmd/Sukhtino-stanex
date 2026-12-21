from conftest import PASSWORD, PHONE

FAULT = {"station_id": "S1", "equipment_type": "نازل", "description": "نازل سوخت نمی‌دهد",
         "affected_area": "سکوی یک", "is_safety_risk": False}


def request_code(client, purpose):
    return client.post("/auth/otp/request", json={"phone": PHONE, "purpose": purpose})


def test_sms_and_reset_are_disabled_by_default(client, world):
    assert request_code(client, "login").status_code == 503
    assert request_code(client, "password_reset").status_code == 503
    body = {"phone": PHONE, "code": "123456", "new_password": "NewPass123!"}
    assert client.post("/auth/password-reset", json=body).status_code == 503


def test_reset_flow_works_when_enabled(client, world, env):
    env.setenv("SOOKHTYAR_PASSWORD_RESET_ENABLED", "true")
    env.setenv("OTP_DEV_MODE", "true")
    old_headers = world.headers("tech")
    code = request_code(client, "password_reset").json()["development_code"]
    body = {"phone": PHONE, "code": code, "purpose": "password_reset"}
    assert client.post("/auth/otp/verify", json=body).status_code == 200
    body["new_password"] = "NewPass123!"
    assert client.post("/auth/password-reset", json=body).status_code == 200
    assert world.login(PHONE, "NewPass123!").status_code == 200
    assert world.login(PHONE, PASSWORD).status_code == 401
    assert client.get("/auth/me", headers=old_headers).status_code == 401
    assert client.post("/auth/password-reset", json=body).status_code == 400


def test_sms_login_in_dev_mode(client, world, env):
    env.setenv("OTP_DEV_MODE", "true")
    code = request_code(client, "login").json()["development_code"]
    assert client.post("/auth/otp/verify", json={"phone": PHONE, "code": code}).status_code == 200


def test_technician_logs_in_with_phone_or_username(client, world):
    assert world.login(PHONE).status_code == 200
    assert world.login("tech").status_code == 200
    assert world.login(PHONE, "wrong-password").status_code == 401


def test_several_faults_can_be_registered(client, world):
    headers = world.headers("op")
    ids = []
    for key in ("fault-key-1", "fault-key-2", "fault-key-3"):
        response = client.post("/faults", json=FAULT, headers={**headers, "Idempotency-Key": key})
        assert response.status_code == 201
        ids.append(response.json()["fault_id"])
    ids.append(client.post("/faults", json=FAULT, headers=headers).json()["fault_id"])
    assert len(set(ids)) == 4


def test_former_technician_cannot_change_status(client, world):
    fault = client.post("/faults", json=FAULT, headers=world.headers("op")).json()["fault_id"]
    assert client.post(f"/faults/{fault}/approve", json={}, headers=world.headers("mgr")).status_code == 200
    tech = world.headers("tech")
    assert client.post(f"/faults/{fault}/accept", json={}, headers=tech).status_code == 200
    reason = {"reason": "امکان انجام ندارم"}
    assert client.post(f"/faults/{fault}/unable", json=reason, headers=tech).status_code == 200
    response = client.patch(f"/faults/{fault}/status", json={"status": "IN_PROGRESS"}, headers=tech)
    assert response.status_code == 403


def test_weak_secret_does_not_stop_the_app(env, tmp_path):
    from app import security
    env.setattr(security, "SECRET_FILE", tmp_path / ".secret_key")
    env.setenv("SOOKHTYAR_SECRET_KEY", "short")
    first = security.load_secret_key()
    assert len(first) >= 32 and security.load_secret_key() == first
