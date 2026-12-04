"""Copy a SQLite database to a timestamped backup and keep the newest ones.

    python scripts/backup_db.py DB_PATH BACKUP_DIR [--keep 90]

Uses SQLite's online backup, so it is safe while the site is running.
Keeps no new copy if nothing changed since the newest backup, so a nightly
run doesn't fill the folder with copies of the same data. Does nothing if
the database does not exist yet (the first deploy).
Standard library only, so it runs before `uv sync`.
"""

import argparse
import datetime
import filecmp
import sqlite3
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("db", type=Path)
    parser.add_argument("backup_dir", type=Path)
    parser.add_argument("--keep", type=int, default=90)
    args = parser.parse_args()

    if not args.db.exists():
        print(f"no database at {args.db} yet; nothing to back up")
        return
    args.backup_dir.mkdir(parents=True, exist_ok=True)
    previous = sorted(args.backup_dir.glob(f"{args.db.stem}-*.sqlite3"))
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    target = args.backup_dir / f"{args.db.stem}-{stamp}.sqlite3"

    source = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    dest = sqlite3.connect(target)
    with dest:
        source.backup(dest)
    dest.close()
    source.close()

    if previous and previous[-1] != target and filecmp.cmp(previous[-1], target, shallow=False):
        target.unlink()
        print(f"no changes since {previous[-1].name}; no new backup")
        return

    backups = sorted(args.backup_dir.glob(f"{args.db.stem}-*.sqlite3"))
    for old in backups[:-args.keep] if args.keep > 0 else []:
        old.unlink()
    print(f"backed up to {target} ({min(len(backups), args.keep)} kept)")


if __name__ == "__main__":
    sys.exit(main())
