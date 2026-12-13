from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import Column as C
from sqlalchemy.orm import relationship

from .core import Base, now


class Record(Base):
    __abstract__ = True
    id = C(Integer, primary_key=True)
    created = C(BigInteger, default=now, nullable=False, index=True)


class Audit(Record):
    __tablename__ = "audit"
    action = C(String(100), index=True, nullable=False)
    detail = C(Text, default="")


def log(db, action, detail=""):
    db.add(Audit(action=action, detail=str(detail)[:500]))


class Login(Record):
    __tablename__ = "logins"
    token = C(String(64), unique=True, nullable=False)
    expires = C(BigInteger, index=True)


class Job(Record):
    __tablename__ = "jobs"
    kind = C(String(24), nullable=False)
    status = C(String(20), default="queued", nullable=False)
    args = C(JSON, nullable=False)
    position = C(Integer, default=0)
    accepted = C(Integer, default=0)
    attempts = C(Integer, default=0)
    error = C(Text, default="")
    due = C(BigInteger, default=now)
    __table_args__ = (Index("jobs_pending", "status", "due"),)


class Site(Record):
    __tablename__ = "sites"
    host = C(String(255), unique=True, nullable=False)
    url = C(Text, nullable=False)
    source = C(String(40), index=True)
    country = C(String(80), index=True)
    region = C(String(120), index=True)
    language = C(String(40), index=True)
    category = C(String(120), index=True)
    job_id = C(Integer, ForeignKey("jobs.id"), nullable=False)
    job = relationship(Job, lazy="joined")


class Contact(Record):
    __tablename__ = "contacts"
    address = C(Text, nullable=False)
    fingerprint = C(String(64), unique=True, nullable=False)
    source = C(String(220), nullable=False)
    category = C(String(120), index=True)
    language = C(String(8), default="en", index=True)
    verification = C(String(24), default="pending", index=True)
    status = C(String(24), default="unsubscribed", index=True)
    requested = C(BigInteger)
    confirmed = C(BigInteger)
    consent_version = C(String(48))
    nonce = C(String(64))
    __table_args__ = (Index("contact_audience", "status", "verification", "language"),)


class Suppression(Record):
    __tablename__ = "suppressions"
    fingerprint = C(String(64), unique=True, nullable=False)
    reason = C(String(32), nullable=False)


class Donation(Record):
    __tablename__ = "donations"
    reference = C(String(64), unique=True, nullable=False)
    checkout = C(String(200), unique=True)
    payment = C(String(200), unique=True)
    amount = C(Integer, nullable=False)
    refunded = C(Integer, default=0, nullable=False)
    contributor = C(String(64), index=True)
    anonymous = C(Boolean, nullable=False)
    live_mode = C(Boolean, nullable=False, default=False)
    language = C(String(8))
    status = C(String(20), default="pending", index=True)
    paid_at = C(BigInteger, index=True)


class Event(Record):
    __tablename__ = "payment_events"
    external_id = C(String(240), unique=True, nullable=False)


class Template(Record):
    __tablename__ = "templates"
    language = C(String(8), nullable=False)
    subject = C(String(180), nullable=False)
    body = C(Text, nullable=False)


class Campaign(Record):
    __tablename__ = "campaigns"
    subject = C(String(180), nullable=False)
    body = C(Text, nullable=False)
    language = C(String(8), nullable=False)
    status = C(String(24), default="preparing")


class Mail(Record):
    __tablename__ = "mail"
    kind = C(String(32), nullable=False)
    contact_id = C(Integer, ForeignKey("contacts.id", ondelete="SET NULL"), index=True)
    campaign_id = C(Integer, ForeignKey("campaigns.id"), index=True)
    destination = C(Text)
    subject = C(String(200))
    body = C(Text)
    status = C(String(24), default="queued", index=True)
    sent_at = C(BigInteger)
    nonce = C(String(64))
    __table_args__ = (UniqueConstraint("campaign_id", "contact_id"),)


class News(Record):
    __tablename__ = "news"
    title = C(String(180), nullable=False)
    body = C(Text, nullable=False)
    language = C(String(8), index=True)
