"""All pages, addresses and service responses below are offline test fixtures."""

import json

import httpx
import pytest
from sqlalchemy import select

from app import discovery, integrations, worker
from app.core import DB, cfg
from app.models import Contact, Job, Mail

AUTH = {"permission": "Isolated integration fixture", "authorized": True}
SAMPLE = """<main><a href="https://www.fixture.example.org/home">Site</a>
<a href="/about">About</a><a href="mailto:contact@unit.invalid">Contact</a>
<a href="mailto:person@unit.invalid">Person</a>
<a href="mailto:info@different.invalid">Other</a></main>
<aside><a href="https://excluded.example.org">Other section</a></aside>"""


def submit(admin, source, upload=None, **opts):
    data = json.dumps({**AUTH, "source": source, **opts})
    return admin.post(
        "/api/admin/import", data={"options": data}, files={"file": upload} if upload else None
    )


def process(response):
    assert response.status_code == 200, response.text
    key = response.json()["id"]
    worker.process(key)
    with DB() as db:
        job = db.get(Job, key)
        assert job.status == "done", job.error
        assert job.accepted == 1
        assert not db.scalar(select(Contact))
        assert not db.scalar(select(Mail))


@pytest.mark.parametrize("engine", ["scrapy", "crawlee_python", "crawlee_js"])
def test_installed_engines(admin, engine):
    process(
        submit(
            admin,
            "file",
            ("page.html", SAMPLE),
            engine=engine,
            selector="main",
            locator="https://unit.invalid/page",
        )
    )
    assert admin.get("/api/admin/records/sites").json()["items"][0]["host"] == "fixture.example.org"
    assert admin.get("/api/admin/records/jobs").json()["items"][0]["engine"] == engine


def test_mailpop_review_never_inserts(admin):
    data = {**AUTH, "locator": "https://unit.invalid/contact"}
    files = {"file": ("page.html", SAMPLE)}
    assert (
        admin.post(
            "/api/admin/mailpop", data={**data, "authorized": False}, files=files
        ).status_code
        == 422
    )
    result = admin.post("/api/admin/mailpop", data=data, files=files)
    assert result.status_code == 200, result.text
    matches = result.json()["items"]
    assert [c["email"] for c in matches] == ["contact@unit.invalid"]
    assert matches[0]["score"] > 0
    with DB() as db:
        assert not db.scalar(select(Contact))
        assert not db.scalar(select(Job))
    assert (
        submit(admin, "file", ("page.html", SAMPLE), contacts=True, engine="mailpop").status_code
        == 422
    )


@pytest.mark.parametrize("provider", ["gosom_file", "omkarcloud_file"])
def test_place_exports(admin, provider):
    process(
        submit(
            admin,
            provider,
            (
                "places.csv",
                "WEBSITE,MAIN_CATEGORY,EMAIL,PHONE\nexample.org,Museum,private@example.org,123",
            ),
        )
    )
    row = admin.get("/api/admin/records/sites").json()["items"][0]
    assert row["category"] == "Museum" and row["source"] == provider and "private@" not in str(row)


def test_private_settings_and_blocked_requests(client, monkeypatch):
    assert client.get("/api/admin/integrations").status_code == 401
    assert client.post("/api/login", json={"password": "isolated-test"}).is_success
    monkeypatch.setattr(cfg, "gerapy_token", "private-test-token")
    monkeypatch.setattr(cfg, "gosom_url", "http://127.0.0.1:8080")
    monkeypatch.setattr(cfg, "omkarcloud_key", "")
    result = client.get("/api/admin/integrations")
    assert len(result.json()) == 8
    assert not result.json()["omkarcloud"]["configured"]
    assert "private-test-token" not in result.text
    assert submit(client, "omkarcloud", locator="query").status_code == 422
    assert submit(client, "gosom", locator="../../secret").status_code == 422
    assert submit(client, "gosom", locator="ok", contacts=True).status_code == 422
    assert (
        client.post("/api/admin/integrations/gosom/jobs", json={"query": "example"}).status_code
        == 422
    )


@pytest.mark.parametrize("provider", ["scrapyd", "gerapy", "gosom", "omkarcloud"])
def test_external_contracts(admin, monkeypatch, provider):
    monkeypatch.setattr(cfg, "scrapyd_url", "https://node.invalid")
    monkeypatch.setattr(cfg, "scrapyd_username", "admin")
    monkeypatch.setattr(cfg, "scrapyd_password", "sample-password")
    monkeypatch.setattr(cfg, "gerapy_url", "https://gerapy.invalid")
    monkeypatch.setattr(cfg, "gerapy_token", "test-only")
    monkeypatch.setattr(cfg, "gerapy_client_id", 17)
    monkeypatch.setattr(cfg, "gosom_url", "https://gosom.invalid")
    monkeypatch.setattr(cfg, "omkarcloud_key", "private-key")
    monkeypatch.setattr(cfg, "spider_project", "euro")
    monkeypatch.setattr(cfg, "spider_name", "directory")
    monkeypatch.setattr(discovery, "throttle", lambda *args: None)
    requests = []

    def respond(request):
        path = request.url.path
        requests.append(path)
        if request.url.host == "node.invalid":
            assert request.headers["authorization"].startswith("Basic ")
        if request.url.host == "gerapy.invalid":
            assert request.headers["authorization"] == "Token test-only"
        if path == "/schedule.json":
            assert request.method == "POST" and b"spider=directory" in request.content
            return httpx.Response(200, json={"status": "ok", "jobid": "j1"})
        if path == "/listjobs.json":
            return httpx.Response(
                200,
                json={
                    "finished": [
                        {"id": "j1", "spider": "directory", "args": {"key": "private"}},
                        {"id": "j2", "spider": "secret"},
                    ]
                },
            )
        if path == "/api/client/17/project/euro/spider/directory":
            return httpx.Response(200, json={"job": "j1"})
        if path == "/api/client/17/project/euro/jobs":
            return httpx.Response(
                200, json=[{"id": "j1", "status": "finished", "spider": "directory"}]
            )
        if path == "/items/euro/directory/j1.jl":
            return httpx.Response(200, text='{"url":"example.org","email":"x@example.org"}\n')
        if path == "/api/v1/jobs":
            if request.method == "POST":
                assert json.loads(request.content)["email"] is False
                return httpx.Response(201, json={"id": "j1"})
            return httpx.Response(
                200,
                json=[
                    {"ID": "j1", "Status": "ok", "Name": "Test", "Data": {"Proxies": ["private"]}}
                ],
            )
        if path == "/api/v1/jobs/j1/download":
            return httpx.Response(
                200, text="web_site,category,emails\nexample.org,school,x@example.org\n"
            )
        if path == "/search":
            assert request.url.host == "google-maps-scraper.omkar.cloud"
            assert request.headers["api-key"] == "private-key"
            assert request.url.params["query"] == "Test query"
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"website": "example.org", "phone": "1234", "email": "x@example.org"}
                    ]
                },
            )
        pytest.fail(path)

    client = httpx.Client
    monkeypatch.setattr(
        integrations.httpx,
        "Client",
        lambda **kw: client(transport=httpx.MockTransport(respond), **kw),
    )
    locator = "Test query"
    if provider != "omkarcloud":
        path = f"/api/admin/integrations/{provider}/jobs"
        assert admin.post(path, json={**AUTH, "query": "Test query"}).json() == {"id": "j1"}
        response = admin.get(path)
        assert (
            len(response.json()) == 1
            and response.json()[0]["finished"]
            and "private" not in response.text
        )
        locator = "j1"
    process(submit(admin, provider, locator=locator))
    rows = admin.get("/api/admin/records/sites").json()["items"]
    assert rows[0]["source"] == provider and rows[0]["host"] == "example.org"
    assert "x@example.org" not in str(rows)
    assert requests


def test_empty_gosom_and_nested_export(admin, monkeypatch):
    monkeypatch.setattr(cfg, "gosom_url", "http://127.0.0.1:8080")
    monkeypatch.setattr(integrations, "fetch_json", lambda *a: None)
    assert admin.get("/api/admin/integrations/gosom/jobs").json() == []
    process(
        submit(admin, "omkarcloud_file", ("places.json", '{"results":[{"website":"example.org"}]}'))
    )


def test_running_job_does_not_download(monkeypatch):
    monkeypatch.setattr(cfg, "gosom_url", "https://gosom.invalid")
    monkeypatch.setattr(integrations, "jobs", lambda p: [{"id": "j1", "finished": False}])
    with pytest.raises(integrations.SourceError, match="finished"):
        list(integrations.remote_rows("gosom", "j1"))
