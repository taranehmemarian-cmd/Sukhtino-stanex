"""تست بانک تجهیزات و دامنه دید نقش‌ها (فقط روی دیتابیس موقت)."""
from app import equipment
from app.database import get_connection


def _sql(query, args=()):
    con = get_connection()
    cur = con.execute(query, args)
    con.commit()
    con.close()
    return cur.lastrowid


def test_equipment_flow_and_access(client, world):
    con = get_connection()
    equipment.migrate(con)
    con.close()
    mgr, op, tech = (world.headers(name) for name in ("mgr", "op", "tech"))

    catalog = client.get("/equipment/catalog", headers=mgr).json()
    assert catalog["types"]
    created = client.post("/station-assets", headers=mgr, json={"asset_type": "equipment", "name": "dispenser 1"})
    assert created.status_code == 201, created.text
    asset = created.json()["id"]
    saved = client.put(f"/station-assets/{asset}/details", headers=mgr, json={"type_id": catalog["types"][0]["id"]})
    assert saved.status_code == 200, saved.text

    fault = client.post("/faults", headers=op, json={"station_id": "S1", "equipment_type": "نازل", "description": "test fault"})
    assert fault.status_code == 201, fault.text
    fault_id = fault.json()["fault_id"]
    linked = client.put(f"/faults/{fault_id}/asset", headers=op, json={"asset_id": asset})
    assert linked.status_code == 200, linked.text

    # تکنسین پیش از تخصیص چیزی نمی‌بیند
    assert client.get("/equipment/assets", headers=tech).json()["assets"] == []
    _sql("INSERT INTO fault_assignments(fault_id,technician_id,assigned_at) VALUES(?,?,?)", (fault_id, world.tech_id, "2026-01-01"))
    assert [a["id"] for a in client.get("/equipment/assets", headers=tech).json()["assets"]] == [asset]
    part = client.post(f"/equipment/assets/{asset}/parts", headers=tech, json={"name": "seal", "quantity": 1})
    assert part.status_code == 201, part.text
    history = client.get(f"/equipment/assets/{asset}/history", headers=tech).json()
    assert history["faults"] and history["parts"]

    # تجهیز جایگاه دیگر دیده و متصل نمی‌شود
    _sql("INSERT INTO stations(station_id,station_name) VALUES('S9','other')")
    other = _sql("INSERT INTO station_assets(station_id,asset_type,name) VALUES('S9','equipment','other')")
    assert client.get(f"/equipment/assets/{other}/history", headers=mgr).status_code == 404
    assert client.put(f"/faults/{fault_id}/asset", headers=op, json={"asset_id": other}).status_code == 404

    image = {"kind": "before", "data": "data:image/png;base64,AAAA"}
    assert client.post(f"/equipment/assets/{asset}/images", headers=tech, json=image).status_code == 201
    assert client.post(f"/equipment/assets/{other}/images", headers=tech, json=image).status_code == 404
    report = {"operations": "replaced seal", "test_result": "ok", "parts": [{"name": "seal", "quantity": 2}]}
    assert client.post(f"/equipment/assets/{asset}/reports", headers=tech, json=report).status_code == 201
    category = catalog["categories"][0]["id"]
    assert client.put(f"/equipment/categories/{category}", headers=mgr, json={"name": "x1"}).status_code == 403

    new_type = {"code": "EQ-T", "category_id": catalog["categories"][0]["id"], "name": "test type"}
    assert client.post("/equipment/types", headers=mgr, json=new_type).status_code == 403
