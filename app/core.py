import base64
import hashlib
import hmac
import time
from pathlib import Path
from typing import Literal

from cryptography.fernet import Fernet
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    app_secret: str = ""
    admin_hash: str = ""
    public_url: str = "http://127.0.0.1:8000"
    production: bool = False
    database_url: str = "sqlite:///data/project.db"
    redis_url: str = ""
    goal_eur: int = 0
    privacy_email: str = ""
    stripe_key: str = ""
    stripe_webhook_secret: str = ""
    stripe_live: bool = False
    hosted_url: str = ""
    hosted_name: str = ""
    hosted_secret: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = ""
    test_recipient: str = ""
    bounce_secret: str = ""
    data_hosts: str = ""
    source_user_agent: str = "OneEuroProject/1.0"
    scrapyd_url: str = ""
    scrapyd_username: str = ""
    scrapyd_password: str = ""
    spider_project: str = "euro"
    spider_name: str = "directory"
    gerapy_url: str = ""
    gerapy_token: str = ""
    gerapy_client_id: int = 0
    gosom_url: str = ""
    gosom_token: str = ""
    omkarcloud_key: str = ""
    max_data_mb: int = 128
    data_dir: Path = Path("data")


cfg = Config()
cfg.data_dir.mkdir(parents=True, exist_ok=True)
cfg.public_url = cfg.public_url.rstrip("/")
Lang = Literal["en", "fr", "de", "ar"]


def check_config():
    if cfg.hosted_url:
        from urllib.parse import urlsplit

        u = urlsplit(cfg.hosted_url)
        if (
            u.scheme != "https"
            or not u.hostname
            or u.username
            or u.password
            or "{" in u.netloc
            or not cfg.hosted_name
            or len(cfg.hosted_secret) < 32
            or cfg.stripe_key
        ):
            raise RuntimeError(
                "Configure one approved HTTPS fundraiser URL, HOSTED_NAME and HOSTED_SECRET"
            )
    if cfg.production and cfg.stripe_key and not cfg.stripe_live:
        raise RuntimeError("Keep test payments on a development instance.")
    if len(cfg.app_secret) < 40 or not cfg.admin_hash.startswith("$argon2"):
        raise RuntimeError("Configure APP_SECRET and ADMIN_HASH via scripts/setup.py first.")
    if cfg.production and not (
        cfg.public_url.startswith("https://")
        and cfg.redis_url
        and cfg.database_url.startswith("postgresql+psycopg://")
        and cfg.privacy_email
    ):
        raise RuntimeError(
            "Production requires HTTPS PUBLIC_URL, PostgreSQL, Redis and PRIVACY_EMAIL."
        )
    if cfg.stripe_live and (not cfg.production or not cfg.stripe_key.startswith("sk_live_")):
        raise RuntimeError("Live payments require production with a live key.")
    if not cfg.stripe_live and cfg.stripe_key and not cfg.stripe_key.startswith("sk_test_"):
        raise RuntimeError("Use a test key in test mode.")


def digest(value: str, purpose="email"):
    if purpose == "session":
        purpose += cfg.admin_hash
    return hmac.new(
        cfg.app_secret.encode(), (purpose + "|" + value).encode(), hashlib.sha256
    ).hexdigest()


def cipher():
    return Fernet(base64.urlsafe_b64encode(bytes.fromhex(digest("private", "encryption"))))


def protect(value: str):
    return cipher().encrypt(value.encode()).decode()


def reveal(value: str):
    return cipher().decrypt(value.encode()).decode()


def now():
    return int(time.time())


class Base(DeclarativeBase):
    pass


engine = create_engine(cfg.database_url, pool_pre_ping=True)
if engine.dialect.name == "sqlite":

    @event.listens_for(engine, "connect")
    def sqlite_setup(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=20000")
        conn.execute("PRAGMA journal_mode=WAL")


DB = sessionmaker(engine, expire_on_commit=False)


def database():
    with DB() as db:
        yield db
