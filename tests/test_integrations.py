import hashlib
import hmac
import json
from types import SimpleNamespace

import dns.resolver
import httpx
from sqlalchemy import select

from app import discovery, messaging, worker
from app.core import DB, cfg, now
from app.models import Contact, Job, Mail, Site


def test_hosted_event_verification(client, monkeypatch):
    monkeypatch.setattr(
        cfg, "hosted_url", "https://example.org/give?amount={amount}&anon={anonymous}&lang={lang}"
    )
    monkeypatch.setattr(cfg, "hosted_secret", "s" * 40)
    monkeypatch.setattr(cfg, "hosted_name", "Fixture")
    assert (
        client.post("/api/checkout", json={"amount": 256, "language": "de"})
        .json()["url"]
        .endswith("amount=2.56&anon=true&lang=de")
    )

    def send(offset=0, **kwargs):
        data = {
            "event_id": "unique",
            "transaction": "trans",
            "status": "paid",
            "currency": "eur",
            "amount": 256,
            "live": False,
            **kwargs,
        }
        body = json.dumps(data).encode()
        stamp = str(now() + offset)
        mac = hmac.new(
            cfg.hosted_secret.encode(), stamp.encode() + b"." + body, hashlib.sha256
        ).hexdigest()
        return client.post(
            "/api/hosted-event", content=body, headers={"x-signature": mac, "x-event-time": stamp}
        )

    assert client.post("/api/hosted-event", content=b"{}").status_code == 400
    assert send(-600).status_code == 400
    assert send(live=True).status_code == 400
    assert send(status="refund", refunded=50, event_id="early").status_code == 409
    assert send().is_success and send().is_success
    assert client.get("/api/public").json()["amount"] == 256
    assert send(status="refund", refunded=50, event_id="early").is_success
    assert client.get("/api/public").json()["amount"] == 206
    monkeypatch.setattr(cfg, "production", True)
    assert client.get("/api/public").json()["amount"] == 0


def test_mx_including_null_and_no_answer(monkeypatch):
    for exchange, expected in [("mx.example.org.", "mx"), (".", "no_mx")]:
        monkeypatch.setattr(
            dns.resolver, "resolve", lambda *a, **kw: [SimpleNamespace(exchange=exchange)]
        )
        assert messaging.verify_mx("a@example.org") == expected

    def nx(*a, **kw):
        raise dns.resolver.NXDOMAIN()

    monkeypatch.setattr(dns.resolver, "resolve", nx)
    assert messaging.verify_mx("a@example.org") == "invalid_domain"


def test_smtp_test_recipient_restricted(admin, monkeypatch):
    payload = {"subject": "Fixture", "body": "No delivery", "language": "de"}
    assert (
        admin.post(
            "/api/admin/test", json={**payload, "email": "unauthorized@example.org"}
        ).status_code
        == 422
    )
    calls = []

    class SMTP:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def starttls(self, context):
            calls.append("tls")

        def send_message(self, message):
            calls.append(str(message["To"]))

    monkeypatch.setattr(messaging.smtplib, "SMTP", SMTP)
    monkeypatch.setattr(cfg, "smtp_host", "fixture")
    monkeypatch.setattr(cfg, "smtp_user", "")
    monkeypatch.setattr(cfg, "mail_from", "demo@example.org")
    assert admin.post("/api/admin/test", json=payload).is_success
    worker.dispatch()
    assert calls == ["tls", "fixture@example.org"]
    with DB() as db:
        m = db.scalar(select(Mail))
        assert m.status == "sent" and not m.destination


def test_directory_allowlist_and_robots(admin, monkeypatch):
    monkeypatch.setattr(cfg, "data_hosts", "directory.example.org")
    monkeypatch.setattr(
        discovery.socket,
        "getaddrinfo",
        lambda *a, **kw: [(None, None, None, None, ("8.8.8.8", 443))],
    )
    monkeypatch.setattr(discovery.time, "sleep", lambda s: None)
    requests = []

    def respond(request):
        requests.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private")
        return httpx.Response(
            200,
            text='<main><a href="https://example.org/">Site</a><a href="mailto:a@example.org">Mail</a></main>',
        )

    client = httpx.Client
    monkeypatch.setattr(
        discovery.httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(respond), **kw)
    )
    for route, status in [("/private", "failed"), ("/public", "done")]:
        opts = {
            "source": "directory",
            "format": "html",
            "locator": "https://directory.example.org" + route,
            "selector": "main",
            "authorized": True,
            "permission": "test fixture",
        }
        resp = admin.post("/api/admin/import", data={"options": json.dumps(opts)})
        jid = resp.json()["id"]
        worker.process(jid)
        with DB() as db:
            assert db.get(Job, jid).status == status, db.get(Job, jid).error
    assert requests == ["/robots.txt", "/robots.txt", "/public"]
    with DB() as db:
        assert db.scalar(select(Site.host)) == "example.org" and not db.scalar(select(Contact))


def test_pbf_reader(tmp_path):
    import osmium

    path = tmp_path / "sample.osm.pbf"
    with osmium.SimpleWriter(str(path)) as writer:
        writer.add_node(
            osmium.osm.mutable.Node(
                id=1,
                location=(1.0, 2.0),
                tags={"website": "https://example.org", "amenity": "school"},
            )
        )
    result = list(discovery.rows(path, "pbf", {}))
    assert len(result) == 1 and result[0]["category"] == "school"
