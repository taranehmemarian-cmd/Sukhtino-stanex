"""Safely restore a validated SQLite backup to a target database.

Stop the application before running this command. Existing targets are backed up
before replacement and require an explicit --confirm-replace flag.
"""
from __future__ import annotations

import argparse
import os
from contextlib import closing
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path


def _connect_readonly(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)


def _validate(path: Path) -> None:
    with closing(_connect_readonly(path)) as con, con:
        integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise RuntimeError(f"SQLite integrity check failed for {path}: {integrity}")
        fk_errors = con.execute("PRAGMA foreign_key_check").fetchall()
        if fk_errors:
            raise RuntimeError(
                f"Foreign-key violations found in {path}: {len(fk_errors)} row(s)"
            )


def _copy_database(source: Path, destination: Path) -> None:
    with closing(_connect_readonly(source)) as src, src:
        with closing(sqlite3.connect(destination)) as dst, dst:
            src.backup(dst)
            dst.commit()


def restore(backup_file: Path, target: Path, backup_dir: Path,
            confirm_replace: bool = False) -> Path | None:
    backup_file = backup_file.resolve()
    target = target.resolve()
    backup_dir = backup_dir.resolve()

    if not backup_file.is_file():
        raise FileNotFoundError(f"Backup file not found: {backup_file}")
    if backup_file == target:
        raise ValueError("Backup source and target must be different files")
    if target.exists() and not confirm_replace:
        raise RuntimeError("Target exists; pass --confirm-replace to authorize replacement")

    _validate(backup_file)
    target.parent.mkdir(parents=True, exist_ok=True)
    backup_dir.mkdir(parents=True, exist_ok=True)

    pre_restore_backup = None
    if target.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        pre_restore_backup = backup_dir / f"{target.stem}-pre-restore-{stamp}.db"
        with closing(_connect_readonly(target)) as src, src:
            with closing(sqlite3.connect(pre_restore_backup)) as dst, dst:
                src.backup(dst)
                dst.commit()
        _validate(pre_restore_backup)

    fd, temp_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".restore.tmp", dir=target.parent
    )
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        _copy_database(backup_file, temp_path)
        _validate(temp_path)
        os.replace(temp_path, target)
        # Remove stale SQLite sidecars only after the application has been stopped.
        for suffix in ("-wal", "-shm"):
            sidecar = Path(str(target) + suffix)
            if sidecar.exists():
                sidecar.unlink()
    finally:
        temp_path.unlink(missing_ok=True)

    _validate(target)
    return pre_restore_backup


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Restore a validated SookhtYar SQLite backup")
    parser.add_argument("--backup", required=True, help="Validated backup file")
    parser.add_argument("--target", required=True, help="Target sookhtyar.db path")
    parser.add_argument("--backup-dir", default="backups/database", help="Pre-restore backup directory")
    parser.add_argument("--confirm-replace", action="store_true", help="Explicitly authorize replacing an existing target")
    args = parser.parse_args()
    previous = restore(Path(args.backup), Path(args.target), Path(args.backup_dir), args.confirm_replace)
    print(f"Restore completed: {Path(args.target).resolve()}")
    if previous:
        print(f"Pre-restore backup: {previous}")
