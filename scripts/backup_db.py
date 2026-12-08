#!/usr/bin/env python3
"""Резервная копия SQLite без остановки сервера.

    python scripts/backup_db.py                 # в backups/fitly-ГГГГММДД-ЧЧММСС.sqlite3
    python scripts/backup_db.py /path/to/dir    # в указанную папку
    python scripts/backup_db.py --keep 14       # оставить 14 последних копий

Используется sqlite3 backup API: копия согласована, даже если сервер пишет в базу.
"""
import argparse
import glob
import os
import sqlite3
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fitly import config  # noqa: E402


def backup(source, target_dir, keep=0):
    if not os.path.isfile(source):
        raise SystemExit("База не найдена: %s" % source)
    os.makedirs(target_dir, exist_ok=True)
    target = os.path.join(target_dir, "fitly-%s.sqlite3" % datetime.now().strftime("%Y%m%d-%H%M%S"))
    src = sqlite3.connect(source)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
        if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise SystemExit("Копия не прошла проверку целостности: %s" % target)
    finally:
        dst.close()
        src.close()
    if keep > 0:
        for old in sorted(glob.glob(os.path.join(target_dir, "fitly-*.sqlite3")))[:-keep]:
            os.remove(old)
    return target


def main():
    parser = argparse.ArgumentParser(description="Резервная копия базы Fitly")
    parser.add_argument("target_dir", nargs="?", default=os.path.join(config.PROJECT_ROOT, "backups"))
    parser.add_argument("--db", default=config.DEFAULT_DATABASE_FILE, help="путь к базе (по умолчанию FITLY_DB_PATH)")
    parser.add_argument("--keep", type=int, default=0, help="сколько последних копий оставить (0 — все)")
    args = parser.parse_args()
    print(backup(args.db, args.target_dir, args.keep))


if __name__ == "__main__":
    main()
