"""Opérations exposées par le service comptable (HTTP ou appel direct en développement/tests).

Le service comptable ne connaît pas les utilisateurs : l'application principale authentifie la
personne, vérifie ses droits puis transmet son identifiant (« actor ») et les filtres de périmètre.
"""
from decimal import Decimal

from ..utils import DomainError
from . import ledger
from .db import AccSession

FILTER_KEYS = ("department_id", "commune_id", "quartier_id", "point_id", "merchant_id", "product_id")


def _filters(params):
    return {k: params.get(k) for k in FILTER_KEYS if params.get(k)}


def _days(params):
    today = ledger.local_today()
    end = ledger.parse_day(params.get("end"), today)
    start = ledger.parse_day(params.get("start"), end.replace(day=1))
    if start > end:
        raise DomainError("La date de début doit précéder la date de fin.")
    return start, end


def op_dashboard(params, actor):
    start, end = _days(params)
    return ledger.dashboard(start, end, _filters(params))


def op_journal(params, actor):
    return {"entries": ledger.journal(params.get("limit") or 200, params.get("before"), params.get("type"),
                                      _filters(params))}


def op_chart(params, actor):
    return {"chart": {k: {"label": v[0], "nature": v[1]} for k, v in ledger.CHART.items()}}


def op_anomalies(params, actor):
    return {"anomalies": ledger.anomalies(params.get("status"))}


def op_resolve(params, actor):
    a = ledger.resolve_anomaly(params.get("id"), actor, params.get("status"), params.get("resolution"),
                               params.get("correction_seq"))
    AccSession.commit()
    return {"id": a.id, "status": a.status}


def op_closures(params, actor):
    return {"closures": ledger.closures()}


def op_integrity(params, actor):
    problems = ledger.integrity_check()
    AccSession.commit()
    return {"problems": problems}


def op_reverse(params, actor):
    entry = ledger.reverse(int(params.get("seq") or 0), actor, params.get("reason"))
    AccSession.commit()
    return ledger.serialize(entry)


def op_manual(params, actor):
    lines = [(l.get("account"), Decimal(str(l.get("debit") or 0)), Decimal(str(l.get("credit") or 0)))
             for l in params.get("lines") or []]
    entry = ledger.manual_entry(actor, params.get("label"), lines, _filters(params), params.get("justification"))
    AccSession.commit()
    return ledger.serialize(entry)


def op_status(params, actor):
    from .consumer import totals
    from .models import Cursor
    cur = AccSession.get(Cursor, "outbox")
    return {"position": cur.position if cur else 0, "events": totals()}


def op_backups(params, actor):
    from . import backup
    return backup.overview()


def op_replay(params, actor):
    """Reprise contrôlée d'un événement rejeté (readme_cons §22) : remis en file, retraité par le worker."""
    from .consumer import mark_retry
    event_id = mark_retry(str(params.get("event_id") or ""))
    AccSession.commit()
    return {"event_id": event_id}


OPS = {"backups": op_backups, "replay": op_replay, "dashboard": op_dashboard, "journal": op_journal, "chart": op_chart, "anomalies": op_anomalies,
       "resolve": op_resolve, "closures": op_closures, "integrity": op_integrity, "reverse": op_reverse,
       "manual": op_manual, "status": op_status}
WRITE_OPS = ("replay", "resolve", "integrity", "reverse", "manual")


def dispatch(op, params, actor):
    if op not in OPS:
        raise DomainError("Opération comptable inconnue.")
    try:
        return OPS[op](params or {}, actor or "system")
    except Exception:
        AccSession.rollback()
        raise
