"""Consommateur d'événements du service comptable (§16.1, §22).

Source : l'outbox opérationnelle (lecture seule, par ordre de séquence). Chaque événement est traité
une seule fois (table acc_processed_events) ; une erreur n'arrête jamais la chaîne : elle devient une
anomalie comptable à traiter. Les trous de séquence (transactions encore en cours) sont attendus
GAP_WAIT secondes avant d'être considérés comme définitifs (transaction annulée).
"""
import logging
from datetime import datetime, timedelta

from sqlalchemy import select, text

from ..utils import DomainError, utcnow
from . import ledger
from .db import AccSession
from .models import Cursor, ProcessedEvent

log = logging.getLogger("ytioune.accounting")
GAP_WAIT = 60
BATCH = 500


def _cursor():
    cur = AccSession.get(Cursor, "outbox")
    if cur is None:
        cur = Cursor(name="outbox", position=0)
        AccSession.add(cur)
        AccSession.flush()
    return cur


def _parse_time(value):
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return utcnow()


def handle(event):
    """Traite un événement {id, seq, event_type, payload, occurred_at}. Idempotent."""
    if AccSession.get(ProcessedEvent, event["id"]):
        return "duplicate"
    payload = event.get("payload") or {}
    if isinstance(payload, str):
        import json
        payload = json.loads(payload)
    status, entry_seq, error = "ignored", None, ""
    try:
        lines = ledger.rules(event["event_type"], payload)
        if lines:
            dims = dict(payload.get("dims") or {})
            if payload.get("category"):
                dims.setdefault("category", payload["category"])
            label = ledger.LABELS.get(event["event_type"], event["event_type"])
            ref = payload.get("number") or payload.get("reference")
            entry, _ = ledger.post(event["event_type"], lines, dims=dims, event_id=event["id"],
                                   label=f"{label} {ref}" if ref else label,
                                   occurred_at=_parse_time(event.get("occurred_at")))
            status, entry_seq = "posted", entry.seq
    except (DomainError, ArithmeticError, KeyError, ValueError, TypeError) as exc:
        AccSession.rollback()
        status, error = "error", str(exc)[:255]
        ledger.raise_anomaly("event_rejected", f"Événement {event['event_type']} non comptabilisé : {error}"[:255],
                             {"event_id": event["id"], "seq": event.get("seq")})
    AccSession.add(ProcessedEvent(event_id=event["id"], source_seq=int(event.get("seq") or 0),
                                  event_type=event["event_type"], status=status, entry_seq=entry_seq, error=error))
    AccSession.flush()
    return status


def poll_outbox(ops_engine, now=None):
    """Lit les événements suivants dans l'outbox et les comptabilise. Retourne le nombre traité."""
    now = now or utcnow()
    cur = _cursor()
    with ops_engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT seq, id, event_type, payload, occurred_at FROM outbox_events WHERE seq > :pos "
            "ORDER BY seq LIMIT :n"), {"pos": cur.position, "n": BATCH}).mappings().all()
    processed, expected = 0, cur.position + 1
    for row in rows:
        if row["seq"] != expected:
            # Trou : transaction en cours (attendre) ou annulée (ignorer après GAP_WAIT).
            if now - _parse_time(row["occurred_at"]) < timedelta(seconds=GAP_WAIT):
                break
        result = handle(dict(row))
        AccSession.commit()
        processed += int(result != "duplicate")
        cur = _cursor()
        cur.position = row["seq"]
        AccSession.commit()
        expected = row["seq"] + 1
    return processed


def mark_retry(event_id):
    """Marque un événement rejeté pour retraitement (après correction de sa cause)."""
    row = AccSession.get(ProcessedEvent, event_id)
    if row is None or row.status != "error":
        raise DomainError("Seul un événement rejeté peut être repris.")
    row.status = "retry"
    AccSession.flush()
    return event_id


def retry_marked(ops_engine, limit=50):
    """Retraite les événements marqués « retry » : relus dans l'outbox par identifiant, idempotents."""
    rows = AccSession.scalars(select(ProcessedEvent).where(ProcessedEvent.status == "retry").limit(limit)).all()
    done = 0
    for row in rows:
        with ops_engine.connect() as conn:
            ev = conn.execute(text("SELECT seq, id, event_type, payload, occurred_at FROM outbox_events "
                                   "WHERE id = :i"), {"i": row.event_id}).mappings().first()
        AccSession.delete(row)
        AccSession.flush()
        if ev is None:
            AccSession.add(ProcessedEvent(event_id=row.event_id, source_seq=row.source_seq,
                                          event_type=row.event_type, status="error",
                                          error="Événement introuvable dans l'outbox"))
        else:
            handle(dict(ev))
        AccSession.commit()
        done += 1
    return done


def totals():
    rows = AccSession.execute(text("SELECT status, COUNT(*) FROM acc_processed_events GROUP BY status")).all()
    return {status: int(count) for status, count in rows}

