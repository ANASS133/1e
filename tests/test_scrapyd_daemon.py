"""Real loopback integration test with a throwaway project and no external requests."""

import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

from app import integrations
from app.core import cfg


def test_scrapyd_round_trip(tmp_path, monkeypatch):
    src = Path(__file__).resolve().parents[1] / "connectors"
    directory = tmp_path / "connectors"
    directory.mkdir()
    inbox = tmp_path / "data" / "scrapyd" / "inbox"
    inbox.mkdir(parents=True)
    (inbox / "test.html").write_text(
        '<a href="https://fixture.example.org/">Fixture</a><a href="mailto:test@example.org">Mail</a>'
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    monkeypatch.setattr(cfg, "scrapyd_url", f"http://127.0.0.1:{port}")
    monkeypatch.setattr(cfg, "scrapyd_username", "")
    monkeypatch.setattr(cfg, "spider_project", "euro")
    monkeypatch.setattr(cfg, "spider_name", "directory")
    shutil.copyfile(src / "euro_spider.py", directory / "euro_spider.py")
    (directory / "scrapy.cfg").write_text(
        (src / "scrapy.cfg").read_text().replace("6800", str(port))
    )
    with (tmp_path / "daemon.log").open("wb") as log:
        proc = subprocess.Popen(
            [sys.executable, "-m", "scrapyd"], cwd=directory, stdout=log, stderr=subprocess.STDOUT
        )
        try:
            for _ in range(90):
                if proc.poll() is not None:
                    raise AssertionError((tmp_path / "daemon.log").read_text()[-1500:])
                try:
                    assert integrations.jobs("scrapyd") == []
                    break
                except httpx.ConnectError:
                    time.sleep(0.4)
            job = integrations.start_job("scrapyd", "", "en")
            for _ in range(100):
                if any(j["finished"] and j["id"] == job for j in integrations.jobs("scrapyd")):
                    break
                time.sleep(0.5)
            rows = list(integrations.remote_rows("scrapyd", job))
            assert [row["url"] for row in rows] == ["https://fixture.example.org/"]
        finally:
            proc.terminate()
            proc.wait(timeout=15)
