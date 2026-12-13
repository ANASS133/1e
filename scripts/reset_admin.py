"""Rotate the administrator password without changing any encryption keys."""

import secrets
from pathlib import Path

from argon2 import PasswordHasher
from dotenv import set_key

path = Path(__file__).resolve().parents[1] / ".env"
if not path.exists():
    raise SystemExit("Run scripts/setup.py first")
password = secrets.token_urlsafe(18)
set_key(str(path), "ADMIN_HASH", PasswordHasher().hash(password), quote_mode="always")
path.chmod(0o600)
print("Store this new password now:", password)
print("Restart the API to activate it. Old sessions will no longer be valid.")
