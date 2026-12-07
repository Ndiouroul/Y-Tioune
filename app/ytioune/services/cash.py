"""Service Cash Management : journal de caisse quotidien et remise des recettes (§11, §19.11).

Le montant attendu est calculé par le serveur (paiements confirmés − remboursements − dépenses payées
par la caisse du point). Le responsable de point déclare ce qu'il reverse ; le responsable de quartier
saisit ce qu'il a réellement reçu. Tout écart reste ouvert jusqu'à justification.
"""
from datetime import datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from flask import current_app
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..db import Session, lock_row
from ..models import CashSession, Expense, Payment, Point, Refund
from ..utils import DomainError, NotFound, money, utcnow
from . import access, organization
from .common import audit, emit, notify_many

REMIT_METHODS = ("cash", "wave", "orange_money")
EXPENSE_CATEGORIES = {"transport": "Transport", "manutention": "Manutention", "fournitures": "Fournitures",
                      "communication": "Communication", "loyer": "Loyer", "salaires": "Salaires et primes",
                      "entretien": "Entretien", "autre": "Autre"}
EXPENSE_SOURCES = {"caisse_point": "Caisse du point", "caisse_centrale": "Caisse centrale", "banque": "Banque",
                   "wave": "Wave (compte société)", "avance": "Avance à justifier"}


def _tz():
    return ZoneInfo(current_app.config.get("TIMEZONE", "Africa/Dakar"))


def local_today():
    return datetime.now(_tz()).date()


def day_bounds(day):
    start = datetime.combine(day, time.min, tzinfo=_tz()).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    return start, start + timedelta(days=1)


def expected_for(point_id, day):
    """Sommes attendues par moyen de paiement pour la journée (calcul serveur)."""
    start, end = day_bounds(day)
    result = {m: Decimal("0") for m in REMIT_METHODS}
    for method, total in Session.execute(
            select(Payment.method, func.coalesce(func.sum(Payment.amount), 0))
            .where(Payment.point_id == point_id, Payment.status.in_(("confirmed", "refunded")),
                   Payment.confirmed_at >= start, Payment.confirmed_at < end, Payment.method.in_(REMIT_METHODS))
            .group_by(Payment.method)):
        result[method] += Decimal(total)
    for method, total in Session.execute(
            select(Payment.method, func.coalesce(func.sum(Refund.amount), 0))
            .join(Payment, Refund.payment_id == Payment.id)
            .where(Payment.point_id == point_id, Refund.created_at >= start, Refund.created_at < end,
                   Payment.method.in_(REMIT_METHODS)).group_by(Payment.method)):
        result[method] -= Decimal(total)
    spent = Session.scalar(select(func.coalesce(func.sum(Expense.amount), 0)).where(
        Expense.point_id == point_id, Expense.source == "caisse_point", Expense.created_at >= start,
        Expense.created_at < end)) or 0
    result["cash"] -= Decimal(spent)
    return {k: money(v) for k, v in result.items()}


def session_for(point_id, day):
    cs = Session.scalar(select(CashSession).where(CashSession.point_id == point_id, CashSession.day == day))
    if cs is None:
        try:
            with Session.begin_nested():
                cs = CashSession(point_id=point_id, day=day)
                Session.add(cs)
                Session.flush()
        except IntegrityError:
            cs = Session.scalar(select(CashSession).where(CashSession.point_id == point_id, CashSession.day == day))
    if cs.status == "open":
        cs.expected = {k: str(v) for k, v in expected_for(point_id, day).items()}
    return cs


def _amounts(form, prefix):
    values = {}
    for m in REMIT_METHODS:
        value = money(form.get(f"{prefix}_{m}") or 0)
        if value < 0:
            raise DomainError("Les montants doivent être positifs.")
        values[m] = value
    return values


def submit(actor, point_id, day, form):
    """Étapes 1 à 6 : le responsable de point vérifie et déclare le reversement."""
    access.require_point(actor, point_id, ("owner", "quartier_manager", "point_manager"))
    cs = session_for(point_id, day)
    cs = Session.scalar(lock_row(select(CashSession).where(CashSession.id == cs.id)))
    if cs.status != "open":
        raise DomainError("Cette journée a déjà été remise.")
    declared = _amounts(form, "declared")
    cs.expected = {k: str(v) for k, v in expected_for(point_id, day).items()}
    cs.declared = {k: str(v) for k, v in declared.items()}
    cs.comment = (form.get("comment") or "").strip()[:2000]
    cs.status, cs.submitted_by_id, cs.submitted_at = "submitted", actor.id, utcnow()
    point = Session.get(Point, point_id)
    notify_many([u.id for u in organization.quartier_managers(point.quartier_id)], "cash",
                f"Remise de caisse — {point.name}", f"Journée du {day:%d/%m/%Y} : {sum(declared.values())} FCFA déclarés.",
                link=f"/gestion/caisse/{cs.id}")
    audit(actor, "cash.submitted", "cash_session", cs.id, after=cs.declared)
    return cs


def confirm_receipt(actor, session_id, form):
    """Étapes 7 à 10 : le responsable de quartier confirme ce qu'il a réellement reçu."""
    cs = Session.scalar(lock_row(select(CashSession).where(CashSession.id == session_id)))
    if not cs:
        raise NotFound("Journée de caisse introuvable.")
    access.require(access.can_manage_point(actor, cs.point_id, ("owner", "department_manager", "commune_manager",
                                                                 "quartier_manager")),
                   "Seul le responsable de quartier confirme la réception des recettes.")
    if cs.status != "submitted":
        raise DomainError("Cette remise n'est pas en attente de réception.")
    if cs.submitted_by_id == actor.id:
        raise DomainError("La réception doit être confirmée par une autre personne que celle qui a remis.")
    received = _amounts(form, "received")
    expected = {k: Decimal(v) for k, v in (cs.expected or {}).items()}
    cs.received = {k: str(v) for k, v in received.items()}
    cs.discrepancy = money(sum(expected.values(), Decimal("0")) - sum(received.values(), Decimal("0")))
    note = (form.get("comment") or "").strip()
    if note:
        cs.comment = (cs.comment + "\n" if cs.comment else "") + f"[Quartier] {note}"[:1000]
    cs.status = "closed" if cs.discrepancy == 0 else "discrepancy"
    cs.closed_by_id, cs.closed_at = actor.id, utcnow()
    point = Session.get(Point, cs.point_id)
    shortfall = {m: money(expected.get(m, 0) - received[m]) for m in REMIT_METHODS}
    emit("cash.remitted", cs.id, day=cs.day.isoformat(), received={k: str(v) for k, v in received.items()},
         shortfall={k: str(v) for k, v in shortfall.items()}, dims=organization.dims_for_point(point))
    if cs.status == "discrepancy":
        managers = [u.id for u in organization.point_managers(point.id)] + [actor.id]
        notify_many(managers, "cash", f"Écart de caisse — {point.name}",
                    f"Journée du {cs.day:%d/%m/%Y} : écart de {cs.discrepancy} FCFA à justifier.",
                    link=f"/gestion/caisse/{cs.id}")
    audit(actor, "cash.received", "cash_session", cs.id, after={"received": cs.received, "gap": cs.discrepancy})
    return cs


def justify(actor, session_id, explanation):
    """Une journée avec écart n'est clôturée qu'une fois l'écart identifié (§11.3)."""
    cs = Session.get(CashSession, session_id)
    if not cs:
        raise NotFound("Journée de caisse introuvable.")
    access.require(access.is_global(actor, "owner", "accountant") or access.can_manage_point(
        actor, cs.point_id, ("department_manager", "commune_manager")),
        "La justification d'un écart revient à la direction, à la comptabilité ou à la hiérarchie.")
    if cs.status != "discrepancy":
        raise DomainError("Aucun écart à justifier.")
    if len((explanation or "").strip()) < 10:
        raise DomainError("Expliquez l'origine de l'écart.")
    cs.comment = (cs.comment + "\n" if cs.comment else "") + f"[Justification] {explanation.strip()}"
    cs.status = "closed"
    audit(actor, "cash.discrepancy_justified", "cash_session", cs.id, reason=explanation)
    return cs


def get(session_id, user):
    cs = Session.get(CashSession, session_id)
    if not cs:
        raise NotFound("Journée de caisse introuvable.")
    access.require(access.can_manage_point(user, cs.point_id) or access.is_global(user, "owner", "accountant"),
                   "Hors de votre périmètre.")
    return cs


def sessions(user, status=None, limit=200):
    q = select(CashSession).order_by(CashSession.day.desc()).limit(limit)
    if status:
        q = q.where(CashSession.status == status)
    ids = access.point_ids_in_scope(user)
    if ids is not None:
        if not ids:
            return []
        q = q.where(CashSession.point_id.in_(ids))
    return Session.scalars(q).all()


# ------------------------------------------------------------------ dépenses autorisées
def record_expense(actor, form, proof=""):
    category = form.get("category")
    if category not in EXPENSE_CATEGORIES:
        raise DomainError("Catégorie de dépense invalide.")
    source = form.get("source")
    if source not in EXPENSE_SOURCES:
        raise DomainError("Source de paiement invalide.")
    amount = money(form.get("amount"))
    if amount <= 0:
        raise DomainError("Montant invalide.")
    label = (form.get("label") or "").strip()[:160]
    if len(label) < 3:
        raise DomainError("Décrivez la dépense.")
    point_id = form.get("point_id") or None
    department_id = form.get("department_id") or None
    advance = None
    if point_id:
        access.require_point(actor, point_id, ("owner", "quartier_manager", "point_manager"))
        point = Session.get(Point, point_id)
        department_id = organization.department_of_point(point)
        dims = organization.dims_for_point(point)
    else:
        access.require(access.has_role(actor, "owner", "department_manager", "accountant"), "Dépense non autorisée.")
        dims = {"department_id": department_id} if department_id else {}
    if source == "caisse_point" and not point_id:
        raise DomainError("La caisse d'un point ne peut financer qu'une dépense de ce point.")
    if source == "avance":
        from ..models import CashAdvance
        advance = Session.scalar(lock_row(select(CashAdvance).where(CashAdvance.id == (form.get("advance_id") or ""))))
        if not advance or advance.status != "open" or advance.remaining < amount:
            raise DomainError("Avance introuvable, soldée ou insuffisante.")
        advance.amount_used += amount
    if not proof and amount >= 10000:
        raise DomainError("Joignez un justificatif pour toute dépense de 10 000 FCFA ou plus.")
    exp = Expense(point_id=point_id, department_id=department_id, category=category, label=label, amount=amount,
                  source=source, cash_advance_id=getattr(advance, "id", None), proof=proof or "", actor_id=actor.id)
    Session.add(exp)
    Session.flush()
    emit("expense.recorded", exp.id, amount=amount, category=category, source=source, label=label, dims=dims)
    audit(actor, "expense.recorded", "expense", exp.id, after={"amount": amount, "source": source})
    return exp


def expenses(user, limit=300):
    q = select(Expense).order_by(Expense.created_at.desc()).limit(limit)
    items = Session.scalars(q).all()
    if access.is_global(user, "owner", "accountant"):
        return items
    points = access.point_ids_in_scope(user) or set()
    deps = access.department_ids_in_scope(user, ("department_manager",)) or set()
    return [e for e in items if (e.point_id and e.point_id in points) or (not e.point_id and e.department_id in deps)
            or e.actor_id == user.id]
