"""Accès de l'application principale au service comptable.

- production : appels HTTP internes (ACCOUNTING_URL + jeton de service) ;
- développement / tests : appel direct du module comptable (sa base reste distincte : tables acc_*).
Les droits sont vérifiés ici (côté application principale) avant tout appel.
"""
import requests
from flask import current_app

from ..db import get_engine
from ..utils import DomainError
from . import access

_local_ready = {"url": None}


def _local():
    from ..accounting import db as acc_db, ledger
    url = current_app.config["ACCOUNTING_DATABASE_URL"]
    if _local_ready["url"] != url:
        acc_db.init(url)
        acc_db.create_all()
        _local_ready["url"] = url
    ledger.settings["signing_key"] = current_app.config.get("ACCOUNTING_SIGNING_KEY") or current_app.config["SECRET_KEY"]
    ledger.settings["timezone"] = current_app.config.get("TIMEZONE", "Africa/Dakar")


def sync():
    """Mode local uniquement : comptabilise immédiatement les événements en attente."""
    if current_app.config.get("ACCOUNTING_URL"):
        return 0
    _local()
    from ..accounting import consumer
    from ..accounting.db import AccSession
    from ..db import Session
    Session.commit()
    try:
        count = consumer.poll_outbox(get_engine()) + consumer.retry_marked(get_engine())
        AccSession.commit()
        return count
    finally:
        AccSession.remove()


def call(op, params=None, actor=None):
    actor_id = getattr(actor, "id", None) or "system"
    url = current_app.config.get("ACCOUNTING_URL")
    if url:
        try:
            resp = requests.post(f"{url}/api/{op}", json={"params": params or {}, "actor": actor_id}, timeout=15,
                                 headers={"Authorization": f"Bearer {current_app.config['ACCOUNTING_API_TOKEN']}"})
        except requests.RequestException:
            raise DomainError("Service comptable momentanément indisponible.")
        data = resp.json() if resp.headers.get("Content-Type", "").startswith("application/json") else {}
        if resp.status_code >= 400:
            raise DomainError(data.get("error") or "Erreur du service comptable.")
        return data
    sync()
    _local()
    from ..accounting.api import dispatch
    from ..accounting.db import AccSession
    try:
        return dispatch(op, params or {}, actor_id)
    finally:
        AccSession.remove()


# ------------------------------------------------------------------ droits (§16.7, §21)
def can_view(user):
    return access.is_global(user, "owner", "accountant") or access.has_role(
        user, "department_manager", "commune_manager", "quartier_manager")


def can_write(user):
    return access.is_global(user, "owner", "accountant")


def scope_filters(user, requested):
    """Restreint les filtres au périmètre de l'utilisateur (un responsable ne voit que son territoire)."""
    filters = {k: v for k, v in (requested or {}).items() if v}
    if access.is_global(user, "owner", "accountant"):
        return filters
    for role in access.active_roles(user):
        if role.role in ("department_manager", "commune_manager", "quartier_manager"):
            key = f"{role.scope_type}_id"
            wanted = filters.get(key)
            if wanted and wanted != role.scope_id:
                continue
            target = {k: v for k, v in filters.items() if k != key}
            ok = all(access.scope_covers(user, k.removesuffix("_id"), v) for k, v in target.items()
                     if k in ("department_id", "commune_id", "quartier_id", "point_id"))
            if ok:
                target[key] = role.scope_id
                return target
    raise DomainError("Périmètre comptable non autorisé.")
