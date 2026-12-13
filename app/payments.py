import hashlib
import hmac
import secrets
from typing import Literal

import stripe
from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select

from .core import Lang, cfg, digest, now, protect
from .messaging import COPY, EmailNotValidError, enqueue_mail, insert_unique, normalize
from .models import Donation, Event, log


def available():
    return bool(cfg.hosted_url or (cfg.stripe_key and cfg.stripe_webhook_secret))


def live_mode():
    return cfg.production if cfg.hosted_url else cfg.stripe_live


def checkout(db, form):
    if not available():
        raise HTTPException(503, "Payments are not configured")
    if cfg.hosted_url:
        url = (
            cfg.hosted_url.replace("{amount}", f"{form.amount / 100:.2f}")
            .replace("{cents}", str(form.amount))
            .replace("{anonymous}", str(form.anonymous).lower())
            .replace("{lang}", form.language)
        )
        return {"url": url}
    ref = secrets.token_hex(24)
    donation = Donation(
        reference=ref,
        amount=form.amount,
        live_mode=cfg.stripe_live,
        anonymous=form.anonymous,
        language=form.language,
    )
    db.add(donation)
    db.flush()
    try:
        session = stripe.checkout.Session.create(
            api_key=cfg.stripe_key,
            mode="payment",
            payment_method_types=["card"],
            client_reference_id=ref,
            payment_intent_data={"metadata": {"project_reference": ref}},
            line_items=[
                {
                    "quantity": 1,
                    "price_data": {
                        "currency": "eur",
                        "unit_amount": form.amount,
                        "product_data": {"name": "The €1 Project · Personal family debt relief"},
                    },
                }
            ],
            success_url=cfg.public_url + "/?return=success&lang=" + form.language,
            cancel_url=cfg.public_url + "/?return=cancel&lang=" + form.language,
            idempotency_key=ref,
        )
    except stripe.StripeError:
        raise HTTPException(502, "Checkout unavailable")
    donation.checkout = session.id
    db.commit()
    return {"url": session.url}


def webhook(db, raw, signature):
    if cfg.hosted_url or not available():
        raise HTTPException(503, "Payments disabled")
    try:
        stripe.Webhook.construct_event(raw, signature, cfg.stripe_webhook_secret)
        # Decode the exact verified JSON, independent of SDK object representations.
        import json

        data = json.loads(raw)
    except (ValueError, stripe.SignatureVerificationError, KeyError, TypeError):
        raise HTTPException(400, "Invalid Stripe event")
    if data.get("livemode") is not cfg.stripe_live:
        raise HTTPException(400, "Unexpected payment mode")
    kind = data["type"]
    obj = data["data"]["object"]
    if not insert_unique(db, Event(external_id=data["id"])):
        return {"received": True}
    if kind in (
        "checkout.session.completed",
        "checkout.session.async_payment_succeeded",
    ):
        d = db.scalar(
            select(Donation)
            .where(Donation.reference == obj.get("client_reference_id"))
            .with_for_update()
        )
        if d and obj.get("payment_status") == "paid":
            if (
                d.live_mode != cfg.stripe_live
                or d.checkout != obj.get("id")
                or d.amount != obj.get("amount_total")
                or obj.get("currency") != "eur"
                or obj.get("mode") != "payment"
                or not obj.get("payment_intent")
            ):
                raise HTTPException(400, "Checkout mismatch")
            if d.status == "pending":
                d.payment = obj["payment_intent"]
                d.paid_at = now()
                d.status = "paid"
                email = (obj.get("customer_details") or {}).get("email")
                acknowledge(db, d, email)
    elif kind == "charge.refunded" and obj.get("payment_intent"):
        d = db.scalar(
            select(Donation).where(Donation.payment == obj["payment_intent"]).with_for_update()
        )
        if not d and (obj.get("metadata") or {}).get("project_reference"):
            raise HTTPException(409, "Retry after checkout event")
        if d:
            d.refunded = max(d.refunded, min(d.amount, int(obj["amount_refunded"])))
            if d.refunded == d.amount:
                d.status = "refunded"
            log(db, "payment.refund", d.id)
    elif kind == "checkout.session.expired":
        d = db.scalar(select(Donation).where(Donation.checkout == obj["id"]).with_for_update())
        if d and d.status == "pending":
            d.status = "expired"
    db.commit()
    return {"received": True}


def acknowledge(db, d, email):
    try:
        email = normalize(email) if email else None
    except EmailNotValidError:
        email = None
    d.contributor = digest(email or d.reference, "donor")
    if email:
        copy = COPY[d.language]
        enqueue_mail(
            db,
            "receipt",
            destination=protect(email),
            subject=copy[3],
            body=f"{copy[4]} €{d.amount / 100:.2f}.",
        )
    log(db, "payment.paid", d.id)


class HostedEvent(BaseModel):
    event_id: str = Field(min_length=1, max_length=120)
    transaction: str = Field(min_length=1, max_length=120)
    status: Literal["paid", "refund"]
    currency: Literal["eur"]
    amount: int = Field(gt=0, le=100000000, strict=True)
    refunded: int = Field(default=0, ge=0, strict=True)
    live: bool
    language: Lang = "en"
    anonymous: bool = True
    email: str | None = Field(default=None, max_length=254)


def hosted_event(db, raw, timestamp, signature):
    if not cfg.hosted_url or len(cfg.hosted_secret) < 32:
        raise HTTPException(503, "Hosted events disabled")
    mac = hmac.new(
        cfg.hosted_secret.encode(), timestamp.encode() + b"." + raw, hashlib.sha256
    ).hexdigest()
    if (
        not secrets.compare_digest(signature.encode(), mac.encode())
        or not timestamp.isascii()
        or not timestamp.isdigit()
        or len(timestamp) > 12
        or abs(now() - int(timestamp)) > 300
    ):
        raise HTTPException(400, "Invalid signature or timestamp")
    try:
        event = HostedEvent.model_validate_json(raw)
    except ValidationError:
        raise HTTPException(422, "Malformed payment event")
    if (
        event.live != live_mode()
        or event.refunded > event.amount
        or (event.status == "paid" and event.refunded)
    ):
        raise HTTPException(400, "Invalid payment mode or amount")
    if not insert_unique(db, Event(external_id="hosted_" + event.event_id)):
        return {"received": True}
    key = "hosted_" + event.transaction
    d = db.scalar(select(Donation).where(Donation.payment == key).with_for_update())
    if d and (d.amount != event.amount or d.live_mode != event.live):
        raise HTTPException(409, "Transaction mismatch")
    if event.status == "paid" and not d:
        d = Donation(
            reference=secrets.token_hex(24),
            payment=key,
            status="paid",
            amount=event.amount,
            language=event.language,
            anonymous=event.anonymous,
            live_mode=event.live,
            paid_at=now(),
        )
        db.add(d)
        db.flush()
        acknowledge(db, d, event.email)
    elif event.status == "refund":
        if not d:
            raise HTTPException(409, "Retry after paid event")
        d.refunded = max(d.refunded, event.refunded)
        if d.refunded == d.amount:
            d.status = "refunded"
        log(db, "payment.refund", d.id)
    db.commit()
    return {"received": True}
