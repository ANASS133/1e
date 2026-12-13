"""Consistent backup for Compose PostgreSQL or the local SQLite profile."""

import argparse
import os
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path

root = Path(__file__).resolve().parents[1]
os.chdir(root)
parser = argparse.ArgumentParser()
parser.add_argument(
    "--sqlite", type=Path, help="Use a local SQLite file instead of Compose PostgreSQL"
)
args = parser.parse_args()
directory = root / "backups"
directory.mkdir(mode=0o700, exist_ok=True)
name = datetime.now(timezone.utc).strftime("one-euro-%Y%m%d-%H%M%S-%f")
path = directory / (name + (".db" if args.sqlite else ".dump"))
if args.sqlite:
    if not args.sqlite.is_file():
        raise SystemExit("Database file missing")
    with sqlite3.connect(args.sqlite) as source, sqlite3.connect(path) as dest:
        source.backup(dest)
        assert dest.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    source.close()
    dest.close()
else:
    compose = ["docker", "compose", "exec", "-T", "db"]
    temp = path.with_suffix(".partial")
    with temp.open("xb") as f:
        subprocess.run(
            [*compose, "pg_dump", "-U", "euro", "-d", "euro", "-Fc"], stdout=f, check=True
        )
    with temp.open("rb") as f:
        subprocess.run(
            [*compose, "pg_restore", "-l"], stdin=f, stdout=subprocess.DEVNULL, check=True
        )
    temp.rename(path)
os.chmod(path, 0o600)
print(path)
