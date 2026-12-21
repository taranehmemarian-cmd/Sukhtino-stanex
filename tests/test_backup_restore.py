import importlib.util
from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "restore_database.py"
SPEC = importlib.util.spec_from_file_location("restore_database", SCRIPT)
restore_module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(restore_module)


class BackupRestoreTests(unittest.TestCase):
    def test_restore_requires_explicit_confirmation_for_existing_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.db"
            target = root / "target.db"
            with closing(sqlite3.connect(source)) as con, con:
                con.execute("CREATE TABLE sample(value TEXT)")
                con.execute("INSERT INTO sample VALUES ('backup')")
            with closing(sqlite3.connect(target)) as con, con:
                con.execute("CREATE TABLE sample(value TEXT)")
                con.execute("INSERT INTO sample VALUES ('target')")
            with self.assertRaises(RuntimeError):
                restore_module.restore(source, target, root / "backups")

    def test_restore_validates_and_preserves_pre_restore_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.db"
            target = root / "target.db"
            with closing(sqlite3.connect(source)) as con, con:
                con.execute("CREATE TABLE sample(value TEXT)")
                con.execute("INSERT INTO sample VALUES ('backup')")
            with closing(sqlite3.connect(target)) as con, con:
                con.execute("CREATE TABLE sample(value TEXT)")
                con.execute("INSERT INTO sample VALUES ('before')")
            previous = restore_module.restore(source, target, root / "backups", True)
            with closing(sqlite3.connect(target)) as con, con:
                self.assertEqual(con.execute("SELECT value FROM sample").fetchone()[0], "backup")
            self.assertIsNotNone(previous)
            self.assertTrue(previous.is_file())
            with closing(sqlite3.connect(previous)) as con, con:
                self.assertEqual(con.execute("SELECT value FROM sample").fetchone()[0], "before")


if __name__ == "__main__":
    unittest.main()
