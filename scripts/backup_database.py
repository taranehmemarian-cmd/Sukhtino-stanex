"""Create a consistent SQLite backup using SQLite's online backup API."""
from __future__ import annotations
import argparse
from datetime import datetime
from pathlib import Path
from contextlib import closing
import sqlite3


def backup(source: Path, destination_dir: Path) -> Path:
    if not source.is_file():
        raise FileNotFoundError(f"Database not found: {source}")
    destination_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = destination_dir / f"{source.stem}-{stamp}.db"
    with closing(sqlite3.connect(f"file:{source.resolve()}?mode=ro", uri=True)) as src, src:
        with closing(sqlite3.connect(target)) as dst, dst:
            src.backup(dst)
            result = dst.execute("PRAGMA integrity_check").fetchone()[0]
            if result != "ok":
                target.unlink(missing_ok=True)
                raise RuntimeError(f"Backup integrity check failed: {result}")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Consistent backup for SookhtYar SQLite database")
    parser.add_argument("--source", required=True, help="Path to sookhtyar.db")
    parser.add_argument("--destination", default="backups/database", help="Backup directory")
    args = parser.parse_args()
    print(backup(Path(args.source), Path(args.destination)))
