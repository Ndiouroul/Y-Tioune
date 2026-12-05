"""Contrôle d'accès aux justificatifs privés (preuves de paiement, dépenses, avances, factures, contrats).

Une clé n'est lisible que si elle est rattachée à un objet du périmètre de l'utilisateur : connaître
(ou deviner) une clé ne suffit pas. Direction et comptable : accès global.
"""
from sqlalchemy import String, cast, select

from ..db import Session
from ..models import CashAdvance, Expense, Merchant, MerchantContract, Payment, PurchaseInvoice, StockLocation
from . import access

MANAGERS = ("department_manager", "commune_manager", "quartier_manager")


def _in(ids, value):
    return ids is None or (value is not None and value in ids)


def can_read(user, key):
    if not user or not key.startswith("private/") or ".." in key.split("/"):
        return False
    if access.is_global(user, "owner", "accountant"):
        return True
    uid = user.id
    points = access.point_ids_in_scope(user, MANAGERS + ("point_manager",))
    for p in Session.scalars(select(Payment).where(Payment.proof == key)):
        if uid in (p.created_by_id, p.payer_id) or (p.point_id and _in(points, p.point_id)):
            return True
    departments = access.department_ids_in_scope(user, ("department_manager",))
    for e in Session.scalars(select(Expense).where(Expense.proof == key)):
        if e.actor_id == uid or (e.point_id and _in(points, e.point_id)) or \
                (e.department_id and _in(departments, e.department_id)):
            return True
    for a in Session.scalars(select(CashAdvance).where(CashAdvance.proof == key)):
        if uid in (a.beneficiary_id, a.created_by_id) or (a.department_id and _in(departments, a.department_id)):
            return True
    quartiers = access.quartier_ids_in_scope(user, MANAGERS)
    for c in Session.scalars(select(MerchantContract).where(MerchantContract.document == key)):
        m = Session.get(Merchant, c.merchant_id)
        if m and (m.user_id == uid or _in(quartiers, m.quartier_id)):
            return True
    stmt = select(PurchaseInvoice).where(cast(PurchaseInvoice.documents, String).contains(key, autoescape=True))
    for inv in Session.scalars(stmt):
        if key not in (inv.documents or []):
            continue
        loc = Session.get(StockLocation, inv.location_id)
        if inv.created_by_id == uid or (loc and _in(departments, loc.department_id)):
            return True
    return False
