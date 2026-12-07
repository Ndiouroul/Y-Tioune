"""Tâches planifiées (worker) : retards de crédit, dettes commerçants, relais de l'outbox vers Redpanda."""
import json
import logging

from flask import current_app
from sqlalchemy import select

from ..db import Session, lock_row
from ..models import OutboxEvent
from ..utils import utcnow
from . import credit, merchants
from .common import claim_job, finish_job

log = logging.getLogger("ytioune.jobs")
_producer = {"client": None}


def _kafka():
    brokers = current_app.config.get("KAFKA_BROKERS")
    if not brokers:
        return None
    if _producer["client"] is None:
        from confluent_kafka import Producer
        _producer["client"] = Producer({"bootstrap.servers": brokers, "enable.idempotence": True, "acks": "all"})
    return _producer["client"]


def relay_outbox(limit=500):
    """Publie les événements non publiés, dans l'ordre (at-least-once ; consommateurs idempotents)."""
    producer = _kafka()
    if producer is None:
        return 0
    topic = current_app.config["KAFKA_TOPIC"]
    events = Session.scalars(lock_row(select(OutboxEvent).where(OutboxEvent.published_at.is_(None))
                                      .order_by(OutboxEvent.seq).limit(limit))).all()
    sent = 0
    for ev in events:
        value = json.dumps({"id": ev.id, "seq": ev.seq, "type": ev.event_type, "source": ev.source,
                            "entity_id": ev.entity_id, "correlation_id": ev.correlation_id,
                            "schema_version": ev.schema_version, "occurred_at": ev.occurred_at.isoformat(),
                            "payload": ev.payload}, ensure_ascii=False)
        try:
            producer.produce(topic, key=ev.event_type.encode(), value=value.encode())
            ev.published_at = utcnow()
            sent += 1
        except Exception as exc:  # file pleine ou broker indisponible : nouvel essai au prochain tick
            ev.attempts += 1
            ev.last_error = str(exc)[:255]
            break
    producer.flush(10)
    Session.commit()
    return sent


def _step(report, name, fn):
    """Étape isolée : son échec est journalisé et n'empêche pas les suivantes."""
    try:
        report[name] = fn()
        Session.commit()
    except Exception:
        Session.rollback()
        log.exception("Étape %s en échec", name)
        report[name] = "error"


def tick():
    report = {}
    from . import platform
    _step(report, "backups", platform.scheduled)
    from . import graph
    _step(report, "graph", graph.sync)
    from . import ai_review
    _step(report, "ai_reviews", ai_review.run)
    day = utcnow().strftime("%Y-%m-%d")
    report["credit"] = credit.run_delinquency()
    report["merchant_late"] = merchants.mark_late_debts()
    Session.commit()
    run = claim_job("daily-housekeeping", f"daily:{day}")
    if run:
        _step(report, "accounting_backups", platform.check_accounting_backups)
        finish_job(run, **{k: str(v) for k, v in report.items()})
        Session.commit()
    try:
        report["outbox"] = relay_outbox()
    except Exception:
        Session.rollback()
        log.exception("Relais outbox en échec")
        report["outbox"] = "error"
    return report
