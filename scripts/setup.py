"""Bootstrap a private local installation without overwriting existing keys."""

import os
import secrets
from pathlib import Path

from argon2 import PasswordHasher

base = Path(__file__).resolve().parent.parent
path = base / ".env"
password = secrets.token_urlsafe(18)
values = dict(
    APP_SECRET=secrets.token_urlsafe(48),
    ADMIN_HASH=PasswordHasher().hash(password),
    POSTGRES_PASSWORD=secrets.token_hex(24),
    BOUNCE_SECRET=secrets.token_urlsafe(32),
)
if path.exists():
    raise SystemExit(".env already exists. Keep its APP_SECRET to read encrypted records.")
with path.open("x", encoding="utf8") as f:
    for line in (base / ".env.example").read_text().splitlines():
        key = line.partition("=")[0]
        f.write((f"{key}='{values[key]}'" if key in values else line) + "\n")
os.chmod(path, 0o600)
print("Save this admin password now (only its hash is stored):", password)
