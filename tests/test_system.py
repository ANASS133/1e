import hashlib
import hmac
import json
import time
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from app import discovery, payments, worker
from app import messaging as msg
from app.core import DB, cfg, digest, now
from app.models import Contact, Donation, Job, Mail, Site, Suppression


def test_authentication(client):
    assert client.get("/api/admin/stats").status_code == 401
    assert client.post("/api/login", json={"password": "wrong"}).status_code == 401
    assert (
        client.post(
            "/api/login",
            json={"password": "isolated-test"},
            headers={"origin": "https://other.example.org"},
        ).status_code
        == 403
    )
    response = client.post("/api/login", json={"password": "isolated-test"})
    assert "HttpOnly" in response.headers["set-cookie"]
    assert client.get("/api/admin/stats").status_code == 200
    client.post("/api/admin/logout")
    assert client.get("/api/admin/settings").status_code == 401


def test_validation_and_limits(client):
    assert (
        client.post(
            "/api/subscribe", json={"email": "bad", "language": "en", "consent": True}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/subscribe", json={"email": "test@example.org", "language": "en", "consent": False}
        ).status_code
        == 422
    )
    for i in range(9):
        r = client.post("/api/login", json={"password": "incorrect"})
    assert r.status_code == 429
    assert client.post("/api/checkout", json={"amount": 2, "language": "en"}).status_code == 422
    assert client.post("/api/checkout", json={"amount": 100, "language": "en"}).status_code == 503


def upload(admin, name, content, **options):
    opts = dict(source="file", permission="Test fixture", authorized=True, **options)
    response = admin.post(
        "/api/admin/import", data={"options": json.dumps(opts)}, files={"file": (name, content)}
    )
    assert response.status_code == 200, response.text
    jid = response.json()["id"]
    worker.process(jid)
    with DB() as db:
        j = db.get(Job, jid)
        assert j.status == "done", j.error
        return j


def test_discovery_only(admin):
    data = "url,category,region,country,language,email\nhttps://www.example.org/path?email=abc,art,west,FR,fr,no@example.org\nexample.org,art,west,FR,fr,\nexample.net,art,east,FR,fr,\n"
    j = upload(admin, "data.csv", data, category="art", region="West", country="fr", language="fr")
    assert (j.position, j.accepted) == (3, 1)
    assert upload(admin, "data.txt", "example.org\ninvalid\nexample.net").accepted == 1
    assert upload(admin, "data.json", '[{"website":"example.org"}]').accepted == 0
    result = admin.get("/api/admin/records/sites?country=FR&category=art&q=example").json()
    assert result["total"] == 1 and result["items"][0]["url"] == "https://www.example.org/path"
    assert admin.get("/api/admin/stats").json()["contacts"] == 0
    assert "Test fixture" in admin.get("/api/admin/records/sites?export=true").text


def test_contact_import_never_subscribes(admin):
    j = upload(
        admin,
        "contacts.csv",
        "email,category,status\nSOMEONE@example.org,=SUM(1),confirmed\nwrong,art,\nsomeone@example.org,art,\n",
        contacts=True,
    )
    assert j.accepted == 1
    with DB() as db:
        c = db.scalar(select(Contact))
        assert c.status == "unsubscribed" and not c.confirmed and "someone" not in c.address
        assert not db.scalar(select(Mail))
        assert db.scalar(select(Job).where(Job.kind == "verify"))
        tid = create_template(admin)
    assert admin.post(f"/api/admin/campaigns/{tid}").status_code == 409
    assert "'=SUM(1)" in admin.get("/api/admin/records/contacts?export=true").text
    assert admin.get("/api/admin/records/contacts?q=someone@example.org").json()["total"] == 1
    assert admin.delete(f"/api/admin/contacts/{c.id}").is_success
    assert upload(admin, "contacts.txt", "someone@example.org", contacts=True).accepted == 0
    with DB() as db:
        assert db.scalar(select(Suppression.fingerprint)) == digest("someone@example.org")
        assert not db.scalar(select(Contact))


def create_template(admin):
    assert admin.post(
        "/api/admin/templates", json={"language": "en", "subject": "Test", "body": "Test body"}
    ).is_success
    return admin.get("/api/admin/records/templates").json()["items"][0]["id"]


def subscribe(admin, monkeypatch):
    monkeypatch.setattr(worker, "verify_mx", lambda address: "mx")
    signup = {"email": "person@example.org", "language": "en", "consent": True}
    assert admin.post("/api/subscribe", json=signup).is_success
    worker.dispatch()
    with DB() as db:
        c = db.scalar(select(Contact))
        assert c.verification == "mx"
        confirmation = db.scalar(select(Mail))
        assert confirmation.status == "preview"
        token = msg.link_token(c, "confirm")
        assert c.status == "pending"
    assert (
        admin.post("/api/consent", json={"action": "confirm", "token": token + "x"}).status_code
        == 400
    )
    assert admin.post("/api/consent", json={"action": "confirm", "token": token}).is_success
    assert admin.get("/api/admin/stats").json()["eligible"] == 1
    return msg.link_token(c, "unsubscribe")


@pytest.mark.parametrize("cancel", [False, True])
def test_double_opt_in_and_last_minute_opt_out(admin, monkeypatch, cancel):
    token = subscribe(admin, monkeypatch)
    tid = create_template(admin)
    assert admin.post(f"/api/admin/campaigns/{tid}").is_success
    worker.dispatch()
    if cancel:
        assert admin.post("/api/unsubscribe/" + token).is_success
    worker.dispatch()
    with DB() as db:
        mail = db.scalar(select(Mail).where(Mail.kind == "campaign"))
        assert mail.status == ("skipped" if cancel else "preview")
        if not cancel:
            assert "List-Unsubscribe" in (cfg.data_dir / "outbox" / f"{mail.id}.eml").read_text(
                encoding="utf8"
            )
    assert admin.post("/api/consent", json={"token": token, "action": "unsubscribe"}).is_success
    assert admin.post(f"/api/admin/campaigns/{tid}").status_code == 409


def test_bounce(admin, monkeypatch):
    subscribe(admin, monkeypatch)
    body = {"email": "person@example.org"}
    assert admin.post("/api/bounces", json=body).status_code == 403
    assert admin.post(
        "/api/bounces", json=body, headers={"Authorization": "Bearer " + cfg.bounce_secret}
    ).is_success
    assert admin.get("/api/admin/stats").json()["eligible"] == 0


def test_checkout_and_signed_events(client, monkeypatch):
    monkeypatch.setattr(cfg, "stripe_key", "sk_test_fixture")
    monkeypatch.setattr(cfg, "stripe_webhook_secret", "whsec_isolated_test")

    def checkout(**kwargs):
        assert kwargs["line_items"][0]["price_data"]["unit_amount"] == 250
        return SimpleNamespace(id="cs_test", url="https://checkout.stripe.com/test")

    monkeypatch.setattr(payments.stripe.checkout.Session, "create", checkout)
    assert client.post(
        "/api/checkout", json={"amount": 250, "language": "en", "anonymous": True}
    ).is_success
    with DB() as db:
        ref = db.scalar(select(Donation.reference))
    obj = dict(
        id="cs_test",
        mode="payment",
        currency="eur",
        payment_status="paid",
        amount_total=250,
        payment_intent="pi_test",
        customer_details={"email": "person@example.org"},
        client_reference_id=ref,
    )

    def send(event_id, kind, data):
        raw = json.dumps(
            {
                "id": event_id,
                "object": "event",
                "type": kind,
                "livemode": False,
                "data": {"object": data},
            }
        )
        ts = str(int(time.time()))
        sig = hmac.new(
            cfg.stripe_webhook_secret.encode(), (ts + "." + raw).encode(), hashlib.sha256
        ).hexdigest()
        return client.post(
            "/api/stripe", content=raw, headers={"stripe-signature": f"t={ts},v1={sig}"}
        )

    assert client.post("/api/stripe", content="{}").status_code == 400
    kind = "checkout.session.completed"
    assert send("evt_bad", kind, {**obj, "amount_total": 100}).status_code == 400
    assert client.get("/api/public").json()["amount"] == 0
    for key in ["evt_ok", "evt_ok", "evt_ok_2"]:
        r = send(key, kind, obj)
        assert r.is_success, r.text
    stats = client.get("/api/public").json()
    assert (stats["amount"], stats["donations"], stats["contributors"]) == (250, 1, 1)
    with DB() as db:
        assert db.scalar(select(func.count()).select_from(Mail)) == 1
        assert db.scalar(select(Contact)) is None
    for i, amount in enumerate([100, 250]):
        assert send(
            "evt_refund" + str(i),
            "charge.refunded",
            dict(payment_intent="pi_test", amount_refunded=amount),
        ).is_success
        assert client.get("/api/public").json()["amount"] == 250 - amount


def test_retry_checkpoint(admin, monkeypatch):
    path = cfg.data_dir / "retry.txt"
    path.write_text("example.org")
    with DB() as db:
        job = msg.queue(
            db,
            "import",
            source="file",
            format="txt",
            file=path.name,
            contacts=False,
            permission="fixture",
        )
        db.commit()
    orig = discovery.rows

    def fail(*args):
        for i in range(500):
            yield {"url": f"x{i}.example.org"}
        raise TimeoutError

    monkeypatch.setattr(discovery, "rows", fail)
    worker.process(job.id)
    with DB() as db:
        j = db.get(Job, job.id)
        assert j.status == "retry" and j.position == 500
        j.due = now()
        db.commit()
    path.write_text("skipped.example.org\n" * 500 + "example.org")
    monkeypatch.setattr(discovery, "rows", orig)
    worker.process(job.id)
    with DB() as db:
        assert db.get(Job, job.id).accepted == 501
        assert db.scalar(select(func.count()).select_from(Site)) == 501


def test_updates(admin):
    assert admin.post(
        "/api/admin/news", json={"subject": "Test update", "body": "Fixture", "language": "ar"}
    ).is_success
    assert not admin.get("/api/public").json()["updates"]
    assert admin.get("/api/public?language=ar").json()["updates"][0]["title"] == "Test update"


def test_formats(tmp_path):
    import zipfile

    import openpyxl

    path = tmp_path / "fixture"
    a = {"source": "file"}
    book = openpyxl.Workbook()
    book.active.append(["URL"])
    book.active.append(["example.org"])
    book.save(path)
    assert list(discovery.rows(path, "xlsx", a)) == [{"url": "example.org"}]
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("rank.csv", "1,example.org")
    assert list(discovery.rows(path, "zip", a))[0]["url"] == "example.org"
    path.write_text(
        '<main><a href="https://example.org">Website</a><a href="mailto:h@example.org">Email</a></main>'
    )
    assert list(
        discovery.rows(
            path, "html", {"locator": "https://directory.example.net", "selector": "main"}
        )
    ) == [{"url": "https://example.org/"}]
    path.write_text('{"results":{"bindings":[{"website":{"value":"example.org"}}]}}')
    assert list(discovery.rows(path, "json", {"source": "wikidata"}))[0]["url"] == "example.org"
    path.write_text('{"elements":[{"tags":{"website":"example.org","addr:state":"West"}}]}')
    assert list(discovery.rows(path, "json", {"source": "osm"}))[0]["region"] == "West"


def test_source_restrictions():
    with pytest.raises(discovery.SourceError):
        discovery.request_params({"source": "github", "locator": "https://localhost:3000"})
    assert discovery.public_host("mailto:a@example.org") is None
    for src, loc in [
        ("osm", "FR"),
        ("wikidata", "Q123"),
        ("commoncrawl", "CC-MAIN-2025-30 example.org"),
    ]:
        assert discovery.request_params({"source": src, "locator": loc})[0].startswith("https://")
    for invalid in [
        "http://127.0.0.1",
        "http://localhost",
        "http://user@example.org",
        "javascript:bad",
    ]:
        assert discovery.public_host(invalid) is None
