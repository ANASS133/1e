"""Consent, suppression, verification and a transactional email outbox."""

import secrets
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import make_msgid

import dns.exception
import dns.resolver
from email_validator import EmailNotValidError as EmailNotValidError
from email_validator import validate_email
from sqlalchemy import exists, select, update
from sqlalchemy.exc import IntegrityError

from .core import cfg, digest, now, protect, reveal
from .models import Campaign, Contact, Job, Mail, Suppression, log

COPY = {
    "en": (
        "Confirm your subscription",
        "Confirm that you want fundraising emails and project updates from The €1 Project. If you didn't request this, ignore this message.",
        "Unsubscribe",
        "Thank you for your contribution",
        "We received your contribution of",
    ),
    "fr": (
        "Confirmez votre inscription",
        "Confirmez que vous souhaitez recevoir les appels aux dons et les nouvelles de The €1 Project. Si vous n’avez rien demandé, ignorez ce message.",
        "Se désinscrire",
        "Merci pour votre contribution",
        "Nous avons reçu votre contribution de",
    ),
    "de": (
        "Anmeldung bestätigen",
        "Bestätigen Sie, dass Sie Spendenaufrufe und Neuigkeiten von The €1 Project erhalten möchten. Falls Sie sich nicht angemeldet haben, ignorieren Sie diese Nachricht.",
        "Abmelden",
        "Vielen Dank für Ihren Beitrag",
        "Wir haben Ihren Beitrag erhalten",
    ),
    "ar": (
        "تأكيد الاشتراك",
        "أكد رغبتك في تلقي طلبات المساهمة وأخبار The €1 Project. إذا لم تطلب الاشتراك فتجاهل هذه الرسالة.",
        "إلغاء الاشتراك",
        "شكرًا على مساهمتك",
        "وصلتنا مساهمتك بقيمة",
    ),
}


def normalize(email):
    return validate_email(
        email.strip(), check_deliverability=False, allow_smtputf8=False
    ).ascii_email.lower()


def queue(db, kind, **args):
    job = Job(kind=kind, args=args)
    db.add(job)
    db.flush()
    return job


def enqueue_mail(db, kind, contact=None, **kwargs):
    mail = Mail(
        kind=kind,
        contact_id=contact.id if contact else None,
        nonce=contact.nonce if contact else None,
        **kwargs,
    )
    db.add(mail)
    db.flush()
    queue(db, "mail", mail_id=mail.id)
    return mail


def suppressed(db, fingerprint):
    return (
        db.scalar(select(Suppression.id).where(Suppression.fingerprint == fingerprint)) is not None
    )


def insert_unique(db, record):
    # SQLite's legacy transaction mode can commit the first SAVEPOINT on release.
    # Start an outer write transaction before inserting a deduplication key.
    if db.bind.dialect.name == "sqlite":
        conn = db.connection()
        if not conn.connection.driver_connection.in_transaction:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
    try:
        with db.begin_nested():
            db.add(record)
            db.flush()
        return True
    except IntegrityError:
        return False


def add_contact(db, email, category, source, language):
    normalized = normalize(email)
    key = digest(normalized)
    if suppressed(db, key):
        return None
    contact = Contact(
        address=protect(normalized),
        fingerprint=key,
        category=category[:120],
        source=source[:220],
        language=language,
    )
    if not insert_unique(db, contact):
        return None
    queue(db, "verify", contact_id=contact.id)
    log(db, "contact.added", contact.id)
    return contact


def request_signup(db, email, language):
    key = digest(normalize(email))
    if suppressed(db, key):
        return
    c = db.scalar(select(Contact).where(Contact.fingerprint == key).with_for_update())
    if not c:
        c = add_contact(db, email, "Newsletter", "Voluntary signup", language)
    if not c or c.status == "confirmed" or (c.requested and now() - c.requested < 600):
        return
    c.requested, c.status, c.language = now(), "pending", language
    c.consent_version, c.nonce = "fundraising-and-updates-v1", secrets.token_hex(24)
    log(db, "consent.requested", c.id)
    enqueue_mail(db, "confirm", c)


def link_token(c, action):
    return str(c.id) + "." + digest(f"{c.id}:{c.nonce}:{c.fingerprint}", action)


def consent(db, token, action):
    try:
        i = int(token.split(".")[0])
        if not 0 < i < 2**31:
            return False
    except ValueError:
        return False
    c = db.get(Contact, i, with_for_update=True)
    if (
        not c
        or not c.nonce
        or not secrets.compare_digest(token.encode(), link_token(c, action).encode())
    ):
        return False
    if action == "unsubscribe":
        suppress(db, c.fingerprint, "unsubscribe")
    elif (
        c.status == "pending" and now() - c.requested < 172800 and not suppressed(db, c.fingerprint)
    ):
        c.status, c.confirmed = "confirmed", now()
        log(db, "consent.confirmed", c.id)
    else:
        return c.status == "confirmed"
    return True


def suppress(db, key, reason):
    c = db.scalar(select(Contact).where(Contact.fingerprint == key).with_for_update())
    insert_unique(db, Suppression(fingerprint=key, reason=reason))
    if c:
        c.status = "suppressed"
        db.execute(
            update(Mail)
            .where(Mail.contact_id == c.id, Mail.status == "queued")
            .values(status="skipped")
        )
        if reason == "bounce":
            db.execute(
                update(Mail)
                .where(
                    Mail.contact_id == c.id,
                    Mail.status == "sent",
                    Mail.id
                    == select(Mail.id)
                    .where(Mail.contact_id == c.id, Mail.status == "sent")
                    .order_by(Mail.id.desc())
                    .limit(1)
                    .scalar_subquery(),
                )
                .values(status="bounced")
            )
    log(db, "suppression." + reason, c.id if c else "")


def eligible():
    return (
        Contact.status == "confirmed",
        Contact.confirmed.is_not(None),
        Contact.consent_version == "fundraising-and-updates-v1",
        Contact.verification == "mx",
        ~exists().where(Suppression.fingerprint == Contact.fingerprint),
    )


def verify_mx(email):
    domain = email.rsplit("@", 1)[1]
    try:
        records = dns.resolver.resolve(domain, "MX", lifetime=6)
        return "mx" if any(str(r.exchange) != "." for r in records) else "no_mx"
    except dns.resolver.NoAnswer:
        return "no_mx"
    except dns.resolver.NXDOMAIN:
        return "invalid_domain"
    # Temporary resolver failures propagate to the queue for retry.


def make_campaign_batch(db, job):
    campaign = db.get(Campaign, job.args["campaign_id"])
    rows = db.scalars(
        select(Contact)
        .where(
            *eligible(),
            Contact.language == campaign.language,
            Contact.id > job.position,
            Contact.id <= job.args["through"],
            Contact.confirmed <= campaign.created,
        )
        .order_by(Contact.id)
        .limit(200)
    ).all()
    for c in rows:
        enqueue_mail(db, "campaign", c, campaign_id=campaign.id)
        job.position = c.id
        job.accepted += 1
    if len(rows) < 200:
        campaign.status = "processed"
        return True
    return False


def compose(db, m):
    c = db.get(Contact, m.contact_id, with_for_update=True) if m.contact_id else None
    if m.kind in ("campaign", "confirm"):
        if not c or c.nonce != m.nonce or suppressed(db, c.fingerprint):
            return
        recipient = reveal(c.address)
        copy = COPY[c.language]
        if m.kind == "confirm":
            if c.status != "pending" or now() - c.requested >= 172800:
                return
            subject = copy[0]
            body = (
                copy[1]
                + "\n\n"
                + cfg.public_url
                + "/?confirm="
                + link_token(c, "confirm")
                + "&lang="
                + c.language
            )
        else:
            campaign = db.get(Campaign, m.campaign_id)
            if c.language != campaign.language or not db.scalar(
                select(Contact.id).where(Contact.id == c.id, *eligible())
            ):
                return
            subject, body = campaign.subject, campaign.body
    else:
        if not m.destination:
            return
        recipient, subject, body = reveal(m.destination), m.subject, m.body
        if suppressed(db, digest(recipient)):
            return
    message = EmailMessage()
    message["Subject"], message["To"] = subject, recipient
    message["From"] = cfg.mail_from or "preview@localhost"
    message["Message-ID"] = make_msgid(
        idstring=str(m.id), domain=message["From"].addresses[0].domain
    )
    if m.kind == "campaign":
        token = link_token(c, "unsubscribe")
        body += f"\n\n{copy[2]}: {cfg.public_url}/?unsubscribe={token}&lang={c.language}"
        message["List-Unsubscribe"] = f"<{cfg.public_url}/api/unsubscribe/{token}>"
        message["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    message.set_content(body + "\n\nThe €1 Project")
    return message


def deliver(db, mail_id):
    m = db.get(Mail, mail_id, with_for_update=True)
    if not m or m.status != "queued":
        return
    message = compose(db, m)
    if not message:
        m.status = "skipped"
    elif not cfg.smtp_host and not cfg.production:
        path = cfg.data_dir / "outbox"
        path.mkdir(mode=0o700, exist_ok=True)
        (path / f"{m.id}.eml").write_bytes(message.as_bytes())
        m.status = "preview"
    else:
        if not cfg.smtp_host or not cfg.mail_from:
            raise RuntimeError("Configure SMTP")
        try:
            with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=15) as server:
                server.starttls(context=ssl.create_default_context())
                if cfg.smtp_user:
                    server.login(cfg.smtp_user, cfg.smtp_password)
                server.send_message(message)
            m.status, m.sent_at = "sent", now()
        except smtplib.SMTPRecipientsRefused as exc:
            if not all(500 <= v[0] < 600 for v in exc.recipients.values()):
                raise
            m.status = "bounced"
            suppress(db, digest(str(message["To"])), "bounce")
    m.destination = None
    log(db, "mail." + m.status, m.id)
