"""Loopback-only browser harness with disposable test credentials and data."""

import os
import secrets
import sys
import tempfile
from pathlib import Path

import uvicorn
from argon2 import PasswordHasher

root = Path(__file__).resolve().parents[1]
os.chdir(root)
sys.path.insert(0, str(root))
tmp = tempfile.TemporaryDirectory()
os.environ.update(
    DATA_DIR=tmp.name,
    DATABASE_URL="sqlite:///" + (Path(tmp.name) / "browser.db").as_posix(),
    REDIS_URL="",
    SMTP_HOST="",
    PRODUCTION="false",
    ADMIN_HASH=PasswordHasher().hash("browser-fixture"),
    APP_SECRET=secrets.token_hex(40),
    HOSTED_URL="",
    STRIPE_KEY="",
    STRIPE_WEBHOOK_SECRET="",
    STRIPE_LIVE="false",
    PUBLIC_URL="http://127.0.0.1:8123",
    BOUNCE_SECRET=secrets.token_hex(40),
    GOAL_EUR="0",
    DATA_HOSTS="",
    OMKARCLOUD_KEY="",
    GOSOM_URL="",
    SCRAPYD_URL="",
    GERAPY_URL="",
)
from app import worker
from app.core import Base, engine
from app.main import app

worker.verify_mx = lambda _: "no_mx"
Base.metadata.create_all(engine)
try:
    uvicorn.run(app, host="127.0.0.1", port=8123, access_log=False)
finally:
    engine.dispose()
