"""Always use an isolated test database. Never read operator credentials."""

import os
import secrets
import tempfile
from pathlib import Path

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

tmp = tempfile.TemporaryDirectory()
test_url = os.getenv("TEST_DATABASE_URL", "sqlite:///" + (Path(tmp.name) / "test.db").as_posix())
if not test_url.startswith("sqlite:") and not test_url.endswith("/one_euro_test"):
    raise RuntimeError("Use a dedicated database named one_euro_test")
os.environ.update(
    DATA_DIR=tmp.name,
    DATABASE_URL=test_url,
    REDIS_URL="",
    SMTP_HOST="",
    PRODUCTION="false",
    ADMIN_HASH=PasswordHasher().hash("isolated-test"),
    APP_SECRET=secrets.token_hex(40),
    HOSTED_URL="",
    STRIPE_KEY="",
    STRIPE_WEBHOOK_SECRET="",
    STRIPE_LIVE="false",
    PUBLIC_URL="http://testserver",
    BOUNCE_SECRET="test" * 12,
    GOAL_EUR="0",
    DATA_HOSTS="",
    OMKARCLOUD_KEY="",
    GOSOM_URL="",
    SCRAPYD_URL="",
    GERAPY_URL="",
    TEST_RECIPIENT="fixture@example.org",
)
from app.core import Base, engine
from app.main import app, local_rates


def pytest_sessionfinish(session, exitstatus):
    engine.dispose()
    tmp.cleanup()


@pytest.fixture(autouse=True)
def reset():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    local_rates.clear()
    yield


@pytest.fixture
def client():
    return TestClient(app, headers={"X-Project": "1"})


@pytest.fixture
def admin(client):
    assert client.post("/api/login", json={"password": "isolated-test"}).status_code == 200
    return client
