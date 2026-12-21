import sqlite3
import unittest
import hashlib
import json
import threading

class A18SQLiteContractTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", timeout=5, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("""CREATE TABLE api_idempotency (
            id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, endpoint TEXT NOT NULL,
            idempotency_key TEXT NOT NULL, request_hash TEXT NOT NULL,
            response_json TEXT NOT NULL, status_code INTEGER NOT NULL,
            UNIQUE(user_id, endpoint, idempotency_key))""")
        self.db.execute("""CREATE TABLE notifications (
            id INTEGER PRIMARY KEY, event_key TEXT)""")
        self.db.execute("CREATE UNIQUE INDEX uq_event_key ON notifications(event_key) WHERE event_key IS NOT NULL")
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def digest(self, payload):
        return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    def test_same_key_same_payload_replays_stored_response_and_status(self):
        payload = {"station_id": "S1", "description": "fault"}
        response = {"fault_id": 41}
        self.db.execute("INSERT INTO api_idempotency VALUES (NULL,1,'POST:/faults','k-12345678',?,?,201)",
                        (self.digest(payload), json.dumps(response)))
        row = self.db.execute("SELECT request_hash,response_json,status_code FROM api_idempotency WHERE user_id=1").fetchone()
        self.assertEqual(row[0], self.digest(payload))
        self.assertEqual(json.loads(row[1]), response)
        self.assertEqual(row[2], 201)

    def test_same_key_different_payload_is_detectable(self):
        payload1, payload2 = {"x": 1}, {"x": 2}
        self.db.execute("INSERT INTO api_idempotency VALUES (NULL,1,'POST:/faults','k-12345678',?,?,201)",
                        (self.digest(payload1), "{}"))
        saved_hash = self.db.execute("SELECT request_hash FROM api_idempotency").fetchone()[0]
        self.assertNotEqual(saved_hash, self.digest(payload2))

    def test_unique_scope_key_constraint(self):
        args = (1, "POST:/faults", "k-12345678", "hash", "{}", 201)
        self.db.execute("INSERT INTO api_idempotency(user_id,endpoint,idempotency_key,request_hash,response_json,status_code) VALUES (?,?,?,?,?,?)", args)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO api_idempotency(user_id,endpoint,idempotency_key,request_hash,response_json,status_code) VALUES (?,?,?,?,?,?)", args)

    def test_duplicate_event_key_creates_single_notification(self):
        self.db.execute("INSERT OR IGNORE INTO notifications(event_key) VALUES (?)", ("fault:7:created",))
        self.db.execute("INSERT OR IGNORE INTO notifications(event_key) VALUES (?)", ("fault:7:created",))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM notifications").fetchone()[0], 1)

    def test_null_event_keys_remain_compatible(self):
        self.db.execute("INSERT INTO notifications(event_key) VALUES (NULL)")
        self.db.execute("INSERT INTO notifications(event_key) VALUES (NULL)")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM notifications").fetchone()[0], 2)

    def test_one_active_assignment_per_technician_is_enforced(self):
        self.db.execute("""CREATE TABLE fault_assignments (
            id INTEGER PRIMARY KEY, fault_id INTEGER NOT NULL,
            technician_id INTEGER NOT NULL, ended_at TEXT)""")
        self.db.execute("CREATE UNIQUE INDEX uq_active_technician ON fault_assignments(technician_id) WHERE ended_at IS NULL")
        self.db.execute("INSERT INTO fault_assignments(fault_id, technician_id) VALUES (10, 7)")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO fault_assignments(fault_id, technician_id) VALUES (11, 7)")
        self.db.execute("UPDATE fault_assignments SET ended_at='2026-12-21T10:00:00' WHERE fault_id=10")
        self.db.execute("INSERT INTO fault_assignments(fault_id, technician_id) VALUES (11, 7)")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM fault_assignments WHERE technician_id=7 AND ended_at IS NULL").fetchone()[0], 1)

    def test_rollback_removes_operation_and_idempotency_record(self):
        self.db.execute("BEGIN")
        self.db.execute("INSERT INTO notifications(event_key) VALUES ('rollback-event')")
        self.db.execute("INSERT INTO api_idempotency(user_id,endpoint,idempotency_key,request_hash,response_json,status_code) VALUES (1,'POST:/faults','rollback-key','h','{}',201)")
        self.db.rollback()
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM notifications").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM api_idempotency").fetchone()[0], 0)

if __name__ == "__main__":
    unittest.main()
