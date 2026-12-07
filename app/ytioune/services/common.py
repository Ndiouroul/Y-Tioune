"""Briques transverses : audit, outbox d'événements, numérotation, notifications, tâches."""
import logging
import uuid

from flask import g, has_request_context, request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..db import Session, lock_row
from ..models import AuditLog, Counter, JobRun, Notification, OutboxEvent, User
from ..utils import utcnow

log = logging.getLogger("ytioune")
SECRET_FIELDS = {"password", "password_hash", "token", "token_hash", "code", "code_hash", "pseudo"}


def correlation_id():
    if has_request_context():
        if not getattr(g, "correlation_id", None):
            g.correlation_id = request.headers.get("X-Correlation-ID", "")[:40] or uuid.uuid4().hex
        return g.correlation_id
    return ""


def _clean(data):
    return {k: (str(v) if v is not None else None) for k, v in (data or {}).items() if k not in SECRET_FIELDS}


def audit(actor, action, resource_type, resource_id="", before=None, after=None, reason=""):
    """Trace une opération sensible (§21.3). Les champs secrets sont toujours exclus."""
    origin = ""
    if has_request_context():
        origin = f"{request.remote_addr or ''} {request.method} {request.path}"[:80]
    Session.add(AuditLog(actor_id=getattr(actor, "id", actor), action=action, resource_type=resource_type,
                         resource_id=str(resource_id or ""), before=_clean(before), after=_clean(after),
                         reason=(reason or "")[:255], correlation_id=correlation_id(), origin=origin))


def emit(event_type, entity_id="", **payload):
    """Écrit l'événement dans l'outbox, dans la même transaction que l'opération (§22.2)."""
    ev = OutboxEvent(id=str(uuid.uuid4()), event_type=event_type, entity_id=str(entity_id or ""),
                     correlation_id=correlation_id(), payload={k: _jsonable(v) for k, v in payload.items()})
    Session.add(ev)
    return ev


def _jsonable(value):
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if value is None or isinstance(value, (bool, int, str)):
        return value
    return str(value)


def next_number(prefix):
    """Numéro de document unique et lisible : PREFIX-AAAA-000001 (compteur verrouillé)."""
    year = utcnow().year
    name = f"{prefix}-{year}"
    counter = Session.scalar(lock_row(select(Counter).where(Counter.name == name)))
    if counter is None:
        try:
            with Session.begin_nested():
                counter = Counter(name=name, value=0)
                Session.add(counter)
                Session.flush()
        except IntegrityError:
            counter = Session.scalar(lock_row(select(Counter).where(Counter.name == name)))
    counter.value += 1
    Session.flush()
    return f"{name}-{counter.value:06d}"


def notify(user_id, category, title, body="", link="", email=False, dedup_key=None):
    """Notification interne (+ email facultatif). Dédupliquée si dedup_key est fourni."""
    if not user_id:
        return None
    if dedup_key and Session.scalar(select(Notification.id).where(Notification.dedup_key == dedup_key)):
        return None
    n = Notification(user_id=user_id, category=category, title=title[:200], body=body, link=link, dedup_key=dedup_key)
    Session.add(n)
    if email:
        user = Session.get(User, user_id)
        if user and user.email:
            from . import mailer
            mailer.send_email(user.email, title, "notification", title=title, body=body, link=link, text=body)
    return n


def notify_owners(actor, title, body="", link=""):
    """Le propriétaire est avisé (notification + email) des actions sensibles : produits, facturation, secrétaires.

    Le propriétaire qui agit lui-même n'est pas notifié ; l'action de sa secrétaire, si."""
    who = getattr(actor, "display_name", "") or getattr(actor, "pseudo", "") or "Un responsable"
    owners = Session.scalars(select(User.id).where(User.is_owner.is_(True), User.is_system.is_(False),
                                                   User.state.notin_(("disabled", "closed")))).all()
    for uid in owners:
        if actor is not None and uid == actor.id:
            continue
        notify(uid, "owner_watch", title, f"{body}\nPar : {who}".strip(), link=link, email=True)


def notify_many(user_ids, *args, **kwargs):
    for uid in {u for u in user_ids if u}:
        kw = dict(kwargs)
        if kw.get("dedup_key"):
            kw["dedup_key"] = f"{kw['dedup_key']}:{uid}"
        notify(uid, *args, **kw)


def claim_job(job, key):
    """Exécution unique d'une tâche planifiée (clé unique), même avec plusieurs workers."""
    try:
        with Session.begin_nested():
            run = JobRun(job=job, key=key)
            Session.add(run)
            Session.flush()
        return run
    except IntegrityError:
        return None


def finish_job(run, **details):
    if run:
        run.status, run.finished_at, run.details = "done", utcnow(), details
