import asyncio
import base64
import csv
import io
import json
import secrets
import subprocess
import tempfile
import threading
import uuid
from collections import defaultdict
from contextlib import asynccontextmanager
from pathlib import Path
from time import monotonic
from typing import Literal

import httpx
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, distinct, func, or_, select
from sqlalchemy.orm import Session

from . import discovery, integrations, payments
from . import messaging as msg
from .core import DB, Lang, cfg, check_config, database, digest, now, protect, reveal
from .models import (
    Audit,
    Campaign,
    Contact,
    Donation,
    Job,
    Login,
    Mail,
    News,
    Site,
    Suppression,
    Template,
    log,
)
from .worker import broker, local_loop


@asynccontextmanager
async def lifespan(app):
    check_config()
    stop = threading.Event()
    if not broker:
        threading.Thread(target=local_loop, args=(stop,), daemon=True).start()
    yield
    stop.set()


app = FastAPI(lifespan=lifespan, docs_url=None if cfg.production else "/docs", redoc_url=None)
local_rates = defaultdict(int)
rate_lock = threading.Lock()


def limit(request, action, maximum):
    key = f"limit:{action}:{request.client.host}:{now() // 60}"
    if broker:
        count = broker.incr(key)
        if count == 1:
            broker.expire(key, 120)
    else:
        with rate_lock:
            if len(local_rates) > 5000:
                for k in list(local_rates):
                    if not k.endswith(":" + str(now() // 60)):
                        del local_rates[k]
            local_rates[key] += 1
            count = local_rates[key]
    if count > maximum:
        raise HTTPException(429, "Too many requests. Please wait one minute.")


@app.middleware("http")
async def boundaries(request, call_next):
    path = request.url.path
    if (
        request.method not in ("GET", "HEAD", "OPTIONS")
        and path not in ("/api/stripe", "/api/bounces", "/api/hosted-event")
        and not path.startswith("/api/unsubscribe/")
    ):
        if (
            request.headers.get("X-Project") != "1"
            or request.headers.get("origin", cfg.public_url) != cfg.public_url
        ):
            return JSONResponse({"detail": "Invalid origin"}, 403)
    size = request.headers.get("content-length", "0")
    maximum = {
        "/api/admin/import": cfg.max_data_mb * 1048576 + 65536,
        "/api/admin/mailpop": integrations.MAX_PAGE + 65536,
    }.get(path, 1048576)
    if not size.isdigit() or int(size) > maximum:
        return JSONResponse({"detail": "Request too large"}, 413)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    if path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "Invalid " + str(exc.errors()[0]["loc"][-1])}, 422)


@app.exception_handler(msg.EmailNotValidError)
async def invalid_email(request, exc):
    return JSONResponse({"detail": "Invalid email address"}, 422)


def auth(request: Request, db: Session = Depends(database)):
    token = request.cookies.get("session", "")
    login = db.scalar(
        select(Login).where(Login.token == digest(token, "session"), Login.expires > now())
    )
    if not login:
        raise HTTPException(401, "Sign in first")
    return login


admin = APIRouter(prefix="/api/admin", dependencies=[Depends(auth)])


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Credentials(Input):
    password: str = Field(min_length=1, max_length=200)


@app.post("/api/login")
def login(
    form: Credentials,
    request: Request,
    response: Response,
    db: Session = Depends(database),
):
    limit(request, "login", 8)
    try:
        PasswordHasher().verify(cfg.admin_hash, form.password)
    except VerificationError:
        log(db, "login.denied")
        db.commit()
        raise HTTPException(401, "Incorrect password")
    token = secrets.token_urlsafe(40)
    db.execute(delete(Login).where(Login.expires <= now()))
    db.add(Login(token=digest(token, "session"), expires=now() + 28800))
    log(db, "login.success")
    db.commit()
    response.set_cookie(
        "session",
        token,
        secure=cfg.public_url.startswith("https://"),
        httponly=True,
        samesite="strict",
        max_age=28800,
        path="/api",
    )
    return {"ok": True}


@admin.post("/logout")
def logout(response: Response, login: Login = Depends(auth), db: Session = Depends(database)):
    db.delete(login)
    log(db, "logout")
    db.commit()
    response.delete_cookie("session", path="/api")
    return {"ok": True}


def public_stats(db):
    amount, count, people = db.execute(
        select(
            func.sum(Donation.amount - Donation.refunded),
            func.count(),
            func.count(distinct(Donation.contributor)),
        ).where(Donation.status == "paid", Donation.live_mode == payments.live_mode())
    ).one()
    return dict(
        amount=amount or 0,
        donations=count,
        contributors=people,
        goal=cfg.goal_eur * 100,
        checkout=payments.available(),
        live=payments.live_mode(),
        provider=cfg.hosted_name if cfg.hosted_url else ("Stripe" if payments.available() else ""),
        privacy=cfg.privacy_email,
    )


def counts(db, model, field):
    return dict(db.execute(select(field, func.count()).select_from(model).group_by(field)).all())


def statistics(db):
    def total(model, *filters):
        return db.scalar(select(func.count()).select_from(model).where(*filters))

    return {
        **public_stats(db),
        "sites": total(Site),
        "contacts": total(Contact),
        "subscribers": total(Contact, Contact.status == "confirmed"),
        "eligible": total(Contact, *msg.eligible()),
        "suppressions": total(Suppression),
        "jobs": counts(db, Job, Job.status),
        "delivery": counts(db, Mail, Mail.status),
        "sources": counts(db, Site, Site.source),
        "languages": counts(db, Contact, Contact.language),
        "verification": counts(db, Contact, Contact.verification),
    }


@app.get("/api/public")
def public(language: Lang = "en", db: Session = Depends(database)):
    updates = db.scalars(
        select(News).where(News.language == language).order_by(News.id.desc()).limit(30)
    )
    return {
        **public_stats(db),
        "updates": [dict(title=n.title, body=n.body, created=n.created) for n in updates],
    }


_stream_lock = threading.Lock()
_stream_cache = {}


def stream_stats(db, private):
    # Many open streams can reuse the same aggregate. Check each admin session separately.
    with _stream_lock:
        expires, cached = _stream_cache.get(private, (0, None))
        if expires <= monotonic():
            cached = statistics(db) if private else public_stats(db)
            _stream_cache[private] = (monotonic() + 2, cached)
        return cached


@app.get("/api/events")
async def events(request: Request, private: bool = False):
    token = request.cookies.get("session", "")

    def snapshot():
        with DB() as db:
            if private and not db.scalar(
                select(Login.id).where(
                    Login.token == digest(token, "session"), Login.expires > now()
                )
            ):
                return None
            return stream_stats(db, private)

    async def stream():
        previous = None
        while not await request.is_disconnected():
            data = await asyncio.to_thread(snapshot)
            if data is None:
                yield "event: expired\ndata: {}\n\n"
                return
            yield ("data: " + json.dumps(data) + "\n\n" if previous != data else ": keepalive\n\n")
            previous = data
            await asyncio.sleep(5 if private else 12)

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )


class Signup(Input):
    email: str = Field(max_length=254)
    language: Lang
    consent: Literal[True]


@app.post("/api/subscribe")
def signup(form: Signup, request: Request, db: Session = Depends(database)):
    limit(request, "signup", 8)
    if cfg.production and not (cfg.smtp_host and cfg.mail_from):
        raise HTTPException(503, "Mail unavailable")
    msg.request_signup(db, form.email, form.language)
    db.commit()
    return {"ok": True, "preview": not cfg.smtp_host}


class Action(Input):
    action: Literal["confirm", "unsubscribe"]
    token: str = Field(max_length=100)


@app.post("/api/consent")
def consent(form: Action, request: Request, db: Session = Depends(database)):
    limit(request, "consent", 30)
    if not msg.consent(db, form.token, form.action):
        raise HTTPException(400, "Invalid or expired link")
    db.commit()
    return {"ok": True}


@app.post("/api/unsubscribe/{token}")
def one_click(token: str, db: Session = Depends(database)):
    if len(token) > 100 or not msg.consent(db, token, "unsubscribe"):
        raise HTTPException(400, "Invalid link")
    db.commit()
    return {"ok": True}


class Address(Input):
    email: str = Field(max_length=254)


@app.post("/api/bounces")
def bounce(form: Address, request: Request, db: Session = Depends(database)):
    if len(cfg.bounce_secret) < 32 or not secrets.compare_digest(
        request.headers.get("authorization", "").encode(),
        ("Bearer " + cfg.bounce_secret).encode(),
    ):
        raise HTTPException(403, "Invalid credentials")
    msg.suppress(db, digest(msg.normalize(form.email)), "bounce")
    db.commit()
    return {"ok": True}


class Gift(Input):
    amount: int = Field(ge=100, le=1000000, strict=True)
    language: Lang
    anonymous: bool = True


@app.post("/api/checkout")
def checkout(form: Gift, request: Request, db: Session = Depends(database)):
    limit(request, "checkout", 12)
    return payments.checkout(db, form)


@app.post("/api/stripe")
async def stripe_event(request: Request):
    raw = await request.body()

    def handle():
        with DB() as db:
            return payments.webhook(db, raw, request.headers.get("stripe-signature", ""))

    return await asyncio.to_thread(handle)


@app.post("/api/hosted-event")
async def hosted_event(request: Request):
    raw = await request.body()

    def handle():
        with DB() as db:
            return payments.hosted_event(
                db,
                raw,
                request.headers.get("x-event-time", ""),
                request.headers.get("x-signature", ""),
            )

    return await asyncio.to_thread(handle)


@admin.get("/stats")
def stats(db: Session = Depends(database)):
    return statistics(db)


@admin.get("/settings")
def settings():
    return {
        "public_url": cfg.public_url,
        "goal_eur": cfg.goal_eur,
        "production": cfg.production,
        "payments": (cfg.hosted_name or "Stripe") + (" Live" if payments.live_mode() else " Test")
        if payments.available()
        else "Disabled",
        "email": "SMTP" if cfg.smtp_host else ("Disabled" if cfg.production else "Local preview"),
        "test_recipient": bool(cfg.test_recipient),
        "database": "PostgreSQL" if cfg.database_url.startswith("postgresql") else "SQLite",
        "workers": "Celery / Redis" if broker else "Local thread",
        "data_hosts": cfg.data_hosts,
        "max_data_mb": cfg.max_data_mb,
        "privacy_email": cfg.privacy_email,
        "sources": discovery.SOURCES,
    }


@admin.get("/integrations")
def integration_catalog():
    return integrations.catalog()


class Schedule(Input):
    permission: str = Field(min_length=3, max_length=220)
    authorized: Literal[True]
    query: str = Field(default="", max_length=200)
    language: Lang = "en"


def remote_call(fn, *args):
    try:
        return fn(*args)
    except integrations.SourceError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (httpx.HTTPError, subprocess.SubprocessError, OSError, ValueError) as exc:
        raise HTTPException(
            502, "Service unavailable. Check the configured URL, credentials and worker logs."
        ) from exc


@admin.get("/integrations/{provider}/jobs")
def service_jobs(provider: Literal["scrapyd", "gerapy", "gosom"]):
    return remote_call(integrations.jobs, provider)


@admin.post("/integrations/{provider}/jobs")
def start_external(
    provider: Literal["scrapyd", "gerapy", "gosom"],
    form: Schedule,
    request: Request,
    db: Session = Depends(database),
):
    limit(request, "schedule", 10)
    job = remote_call(integrations.start_job, provider, form.query, form.language)
    log(db, "external." + provider, f"{job} · {form.permission}")
    db.commit()
    return {"id": job}


@admin.post("/mailpop")
def review_mailpop(
    request: Request,
    locator: str = Form(..., max_length=200),
    permission: str = Form(..., min_length=3, max_length=220),
    authorized: bool = Form(...),
    file: UploadFile | None = None,
    db: Session = Depends(database),
):
    limit(request, "mailpop", 8)
    if (
        not authorized
        or len(permission.strip()) < 3
        or not locator.startswith("https://")
        or not discovery.public_host(locator)
    ):
        raise HTTPException(422, "Enter an authorized HTTPS organizational contact page")
    if not integrations.catalog()["mailpop"]["configured"]:
        raise HTTPException(503, "Install the Node connector dependencies first")
    # Only return candidates to this administrator. Do not create contacts, jobs or addresses in logs.
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "page.html"
        if file:
            if (
                not file.size
                or file.size > integrations.MAX_PAGE
                or not (file.filename or "").lower().endswith((".htm", ".html"))
            ):
                raise HTTPException(422, "Provide an HTML file up to 5 MiB")
            path.write_bytes(file.file.read())
        else:
            remote_call(
                discovery.download,
                {"source": "directory", "locator": locator, "format": "html"},
                path,
            )
        candidates = remote_call(
            integrations.local_records, "mailpop", path, discovery.public_host(locator)[1]
        )
    log(db, "mailpop.review", f"{len(candidates)} results · {permission}")
    db.commit()
    return {"items": candidates}


class Import(Input):
    source: str
    locator: str = Field(default="", max_length=1000)
    permission: str = Field(min_length=3, max_length=220)
    authorized: Literal[True]
    format: str = "csv"
    contacts: bool = False
    country: str = Field(default="", max_length=80)
    region: str = Field(default="", max_length=80)
    category: str = Field(default="", max_length=80)
    language: str = Field(default="", max_length=40)
    defaults: dict[str, str] = Field(default_factory=dict)
    selector: str = Field(default="", max_length=140)
    prefix: str = Field(default="", max_length=120)
    column: str = Field(default="url", max_length=80)
    engine: Literal["scrapy", "crawlee_python", "crawlee_js"] = "scrapy"


@admin.post("/import")
def submit(
    options: str = Form(...),
    file: UploadFile | None = None,
    db: Session = Depends(database),
):
    try:
        a = Import.model_validate_json(options).model_dump()
    except ValidationError:
        raise HTTPException(422, "Provide a source reference and confirm authorization")
    if a["source"] not in discovery.SOURCES or a["format"] not in discovery.FORMATS:
        raise HTTPException(422, "Invalid source or format")
    if a["contacts"] and a["source"] != "file":
        raise HTTPException(422, "Contact imports must be authorized local files")
    upload = a["source"] in {"file", *integrations.EXPORTS}
    if upload:
        if not file or not file.filename or not file.size:
            raise HTTPException(422, "Select a non-empty file")
        fmt = Path(file.filename).suffix[1:].lower()
        if fmt not in discovery.FORMATS or (a["contacts"] and fmt in ("pbf", "zip", "html")):
            raise HTTPException(422, "Unsupported file format")
        if a["source"] in integrations.EXPORTS and fmt not in ("csv", "json", "xlsx", "jsonl"):
            raise HTTPException(422, "Use CSV, XLSX, JSON or JSONL for a Maps export")
        if fmt == "html" and (
            not a["locator"].startswith("https://") or not discovery.public_host(a["locator"])
        ):
            raise HTTPException(422, "Provide the original HTTPS directory URL for the snapshot")
        if fmt == "html" and file.size > integrations.MAX_PAGE:
            raise HTTPException(413, "HTML snapshots are limited to 5 MiB")
        if file.size > min(cfg.max_data_mb, 10 if a["contacts"] else cfg.max_data_mb) * 1048576:
            raise HTTPException(413, "File too large")
        a["format"] = fmt
    elif a["source"] in integrations.REMOTES:
        remote_call(integrations.validate_source, a["source"], a["locator"])
        a["format"] = "jsonl"
    else:
        try:
            a["format"] = discovery.request_params(a)[2]
        except ValueError as e:
            raise HTTPException(422, str(e))
    if a["engine"] != "scrapy" and (
        a["format"] != "html" or not integrations.catalog()[a["engine"]]["configured"]
    ):
        raise HTTPException(422, "Select an installed HTML engine for a directory page")
    a["file"] = uuid.uuid4().hex + "." + a["format"]
    if upload:
        path = cfg.data_dir / a["file"]
        if a["contacts"]:
            path.write_text(protect(base64.b64encode(file.file.read()).decode()))
        else:
            import shutil

            with path.open("wb") as out:
                shutil.copyfileobj(file.file, out)
    job = msg.queue(db, "import", **a)
    log(db, "import.accepted", job.id)
    db.commit()
    return {"id": job.id}


class ContactInput(Address):
    language: Lang
    category: str = Field(min_length=1, max_length=120)
    source: str = Field(min_length=3, max_length=220)
    basis: Literal["Authorized", "Designated inquiry", "Voluntary"]
    authorized: Literal[True]


@admin.post("/contacts")
def create_contact(form: ContactInput, db: Session = Depends(database)):
    c = msg.add_contact(
        db, form.email, form.category, form.basis + " · " + form.source, form.language
    )
    if not c:
        raise HTTPException(409, "Already recorded or suppressed")
    db.commit()
    return {"id": c.id}


@admin.post("/suppress")
def block(form: Address, db: Session = Depends(database)):
    msg.suppress(db, digest(msg.normalize(form.email)), "manual")
    db.commit()
    return {"ok": True}


@admin.delete("/contacts/{cid}")
def remove(cid: int, db: Session = Depends(database)):
    c = db.get(Contact, cid, with_for_update=True)
    if not c:
        raise HTTPException(404, "Contact missing")
    msg.suppress(db, c.fingerprint, "deleted")
    for mid in db.scalars(select(Mail.id).where(Mail.contact_id == cid)):
        (cfg.data_dir / "outbox" / f"{mid}.eml").unlink(missing_ok=True)
    db.delete(c)
    log(db, "contact.deleted", cid)
    db.commit()
    return {"ok": True}


@admin.post("/retry/{jid}")
def retry(jid: int, db: Session = Depends(database)):
    j = db.get(Job, jid, with_for_update=True)
    if not j or j.status != "failed":
        raise HTTPException(409, "Only failed jobs can be retried")
    j.status, j.attempts, j.due = "queued", 0, now()
    if j.kind == "mail":
        m = db.get(Mail, j.args["mail_id"])
        if m:
            m.status = "queued"
    log(db, "job.retried", jid)
    db.commit()
    return {"ok": True}


class TextInput(Input):
    language: Lang
    subject: str = Field(min_length=1, max_length=160, pattern=r"^[^\r\n]+$")
    body: str = Field(min_length=1, max_length=10000)


@admin.post("/templates")
def template(form: TextInput, db: Session = Depends(database)):
    db.add(Template(**form.model_dump()))
    log(db, "template.created")
    db.commit()
    return {"ok": True}


@admin.post("/news")
def post(form: TextInput, db: Session = Depends(database)):
    db.add(News(title=form.subject, language=form.language, body=form.body))
    log(db, "update.published", form.language)
    db.commit()
    return {"ok": True}


@admin.delete("/news/{nid}")
def unpublish(nid: int, db: Session = Depends(database)):
    db.execute(delete(News).where(News.id == nid))
    log(db, "update.removed", nid)
    db.commit()
    return {"ok": True}


@admin.post("/test")
def test_mail(form: TextInput, db: Session = Depends(database)):
    if not cfg.test_recipient:
        raise HTTPException(409, "Configure TEST_RECIPIENT first")
    msg.enqueue_mail(
        db,
        "test",
        destination=protect(msg.normalize(cfg.test_recipient)),
        subject="[Test] " + form.subject,
        body=form.body,
    )
    log(db, "mail.test")
    db.commit()
    return {"ok": True}


@admin.post("/campaigns/{tid}")
def send(tid: int, db: Session = Depends(database)):
    t = db.get(Template, tid)
    if not t:
        raise HTTPException(404, "Template missing")
    if cfg.production and not (cfg.smtp_host and cfg.mail_from):
        raise HTTPException(503, "Configure SMTP first")
    highest = db.scalar(
        select(func.max(Contact.id)).where(*msg.eligible(), Contact.language == t.language)
    )
    if not highest:
        raise HTTPException(409, "No eligible subscribers for this language")
    c = Campaign(subject=t.subject, body=t.body, language=t.language)
    db.add(c)
    db.flush()
    msg.queue(db, "campaign", campaign_id=c.id, through=highest)
    log(db, "campaign.queued", c.id)
    db.commit()
    return {"id": c.id}


TABLES = {
    "sites": Site,
    "contacts": Contact,
    "subscribers": Contact,
    "jobs": Job,
    "logs": Audit,
    "campaigns": Campaign,
    "donations": Donation,
    "templates": Template,
    "news": News,
    "mail": Mail,
    "suppressions": Suppression,
}
HIDDEN = {
    "fingerprint",
    "nonce",
    "reference",
    "address",
    "args",
    "destination",
    "contributor",
    "checkout",
    "payment",
}


def serialize(db, r):
    data = {c.name: getattr(r, c.name) for c in r.__table__.columns if c.name not in HIDDEN}
    if isinstance(r, Contact):
        data["email"] = reveal(r.address)
    if isinstance(r, Job) and r.kind == "import":
        data.update(
            source=r.args["source"],
            engine=r.args.get("engine", "scrapy") if r.args.get("format") == "html" else None,
            permission=r.args["permission"],
            locator=r.args["locator"],
        )
    if isinstance(r, Site):
        data["permission"] = r.job.args["permission"]
        data["locator"] = r.job.args.get("locator", "")
    if isinstance(r, Campaign):
        data["delivery"] = dict(
            db.execute(
                select(Mail.status, func.count())
                .where(Mail.campaign_id == r.id)
                .group_by(Mail.status)
            ).all()
        )
    return data


@admin.get("/records/{table}")
def records(
    table: str,
    q: str = Query("", max_length=254),
    status: str = "",
    category: str = "",
    language: str = "",
    country: str = "",
    region: str = "",
    source: str = "",
    verification: str = "",
    kind: str = "",
    export: bool = False,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: Session = Depends(database),
):
    model = TABLES.get(table)
    if not model:
        raise HTTPException(404, "Unknown table")
    stmt = select(model)
    if model is Donation:
        stmt = stmt.where(Donation.live_mode == payments.live_mode())
    if table == "subscribers":
        stmt = stmt.where(Contact.requested.is_not(None))
    for k, value in dict(
        status=status,
        category=category,
        language=language,
        country=country,
        region=region,
        source=source,
        verification=verification,
        kind=kind,
    ).items():
        if value and hasattr(model, k):
            stmt = stmt.where(func.lower(getattr(model, k)) == value.lower())
    if q:
        conditions = [
            getattr(model, f).icontains(q, autoescape=True)
            for f in [
                "host",
                "url",
                "source",
                "category",
                "action",
                "detail",
                "subject",
                "title",
                "kind",
                "status",
                "error",
                "reason",
            ]
            if hasattr(model, f)
        ]
        if q.isdigit() and len(q) < 10:
            conditions.append(model.id == int(q))
        if model in (Contact, Suppression):
            conditions.append(model.fingerprint == digest(q.lower().strip()))
        stmt = stmt.where(or_(False, *conditions))
    stmt = stmt.order_by(model.id.desc())
    if export:
        if table not in ("contacts", "subscribers", "sites", "donations", "mail"):
            raise HTTPException(403, "Export unavailable")
        log(db, "export", table)
        db.commit()

        def generate():
            with DB() as conn:
                out = io.StringIO()
                writer = csv.writer(out)
                header = True
                for r in conn.scalars(stmt.execution_options(yield_per=200)):
                    data = serialize(conn, r)
                    if header:
                        writer.writerow(data.keys())
                        header = False

                    def safe(v):
                        return (
                            "'" + v
                            if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@"))
                            else v
                        )

                    writer.writerow([safe(v) for v in data.values()])
                    yield out.getvalue()
                    out.seek(0)
                    out.truncate()

        return StreamingResponse(
            generate(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{table}.csv"'},
        )
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    result = db.scalars(stmt.limit(size).offset((page - 1) * size))
    return {"total": total, "items": [serialize(db, r) for r in result]}


app.include_router(admin)
dist = Path(__file__).resolve().parent.parent / "web" / "dist"
if dist.exists():

    @app.get("/admin")
    def dashboard():
        return FileResponse(dist / "index.html")

    app.mount("/", StaticFiles(directory=dist, html=True), name="web")
