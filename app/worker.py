"""SQL is the durable queue. Redis carries only job IDs."""

import logging
import threading

from celery import Celery
from httpx import HTTPStatusError
from redis import Redis
from sqlalchemy import select, update

from .core import DB, cfg, check_config, now
from .discovery import SourceError, process_import
from .messaging import deliver, make_campaign_batch, reveal, verify_mx
from .models import Contact, Job, Mail, log

broker = Redis.from_url(cfg.redis_url, socket_timeout=3) if cfg.redis_url else None
celery = Celery("euro", broker=cfg.redis_url or "memory://")
celery.conf.update(
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    beat_schedule={"dispatch": {"task": "euro.dispatch", "schedule": 2.0}},
)


def due():
    return Job.status.in_(["queued", "retry", "running"]), Job.due <= now()


def process(jid):
    with DB() as db:
        claimed = db.execute(
            update(Job)
            .where(Job.id == jid, *due())
            .values(status="running", due=now() + 600, attempts=Job.attempts + 1)
        )
        db.commit()
        if not claimed.rowcount:
            return
        job = db.get(Job, jid)
        try:
            done = True
            if job.kind == "import":
                process_import(db, job)
            elif job.kind == "verify":
                c = db.get(Contact, job.args["contact_id"])
                if c:
                    c.verification = verify_mx(reveal(c.address))
            elif job.kind == "campaign":
                done = make_campaign_batch(db, job)
            elif job.kind == "mail":
                deliver(db, job.args["mail_id"])
            else:
                raise ValueError("Unknown task")
            job.status, job.error, job.due = ("done" if done else "queued"), "", now()
            if not done:
                job.attempts = 0
            db.commit()
            if done and job.kind == "import":
                (cfg.data_dir / job.args["file"]).unlink(missing_ok=True)
        except Exception as exc:
            db.rollback()
            job = db.get(Job, jid)
            if job.status == "done":
                logging.warning("Snapshot cleanup failed on job %s", jid)
                return
            permanent = isinstance(exc, SourceError)
            job.error = str(exc)[:160] if permanent else type(exc).__name__
            if isinstance(exc, HTTPStatusError):
                job.error += " " + str(exc.response.status_code)
                permanent = exc.response.status_code in (400, 401, 403, 404)
            job.status = "failed" if permanent or job.attempts >= 4 else "retry"
            job.due = now() + min(900, 15 * 2 ** min(job.attempts, 6))
            if job.status == "failed":
                if job.kind == "mail":
                    m = db.get(Mail, job.args["mail_id"])
                    if m:
                        m.status = "failed"
                if job.kind == "verify":
                    c = db.get(Contact, job.args["contact_id"])
                    if c:
                        c.verification = "dns_error"
            log(db, "job." + job.status, f"{job.id} {job.error}")
            db.commit()


@celery.task(name="euro.run", rate_limit="120/m")
def execute(jid):
    check_config()
    process(jid)


@celery.task(name="euro.dispatch")
def dispatch():
    check_config()
    with DB() as db:
        ids = db.scalars(select(Job.id).where(*due()).order_by(Job.due, Job.id).limit(100)).all()
    for jid in ids:
        if broker:
            if broker.set(f"queued:{jid}", 1, ex=10, nx=True):
                execute.delay(jid)
        else:
            process(jid)


def local_loop(stop: threading.Event):
    while not stop.wait(0.6):
        try:
            dispatch()
        except Exception:
            logging.exception("Queue poll failed")
