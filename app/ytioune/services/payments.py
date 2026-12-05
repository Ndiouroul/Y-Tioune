"""Service Payments : paiements au point, Wave, Orange Money, confirmations, remboursements (§10, §19.10).

Règles de sécurité :
- les espèces sont confirmées à l'encaissement (rapprochées chaque soir lors de la remise de caisse) ;
- Wave / Orange Money exigent une référence de transaction unique (pas de réutilisation) ; le paiement
  reste « en vérification » jusqu'à une confirmation serveur à serveur signée (HMAC) OU la validation
  d'un responsable habilité différent de celui qui l'a saisi : le responsable de point ne peut jamais
  déclarer seul un paiement mobile réussi ;
- toute confirmation est idempotente (clé d'événement unique).
"""
import hashlib
import hmac
from decimal import Decimal

from flask import current_app
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..db import Session, lock_row
from ..models import Order, Payment, PaymentEvent, Point, Refund, Sale
from ..utils import Conflict, DomainError, Forbidden, NotFound, money, utcnow
from . import access, organization
from .common import audit, emit, next_number, notify_many

METHODS = {"cash": "Espèces", "wave": "Wave", "orange_money": "Orange Money", "credit": "Crédit client",
           "gpu_wallet": "Rémunération GPU"}
MOBILE = ("wave", "orange_money")
STATUSES = {"initiated": "Initié", "pending": "En attente", "under_review": "En vérification",
            "confirmed": "Confirmé", "refused": "Refusé", "cancelled": "Annulé", "refunded": "Remboursé"}
REVIEW_ROLES = ("owner", "department_manager", "commune_manager", "quartier_manager")
FINAL = ("refused", "cancelled", "refunded")


def _event(payment, status, source, actor=None, key=None, payload=None):
    key = key or f"{payment.id}:{status}:{source}:{utcnow().isoformat()}"
    try:
        with Session.begin_nested():
            Session.add(PaymentEvent(payment_id=payment.id, event_key=key[:120], status=status, source=source,
                                     actor_id=getattr(actor, "id", None), payload=payload or {}))
            Session.flush()
        return True
    except IntegrityError:
        return False  # événement déjà traité (rejeu)


def set_status(payment, status, actor, source, note=""):
    old = payment.status
    payment.status = status
    if note:
        payment.note = note[:255]
    _event(payment, status, source, actor)
    audit(actor, f"payment.{status}", "payment", payment.id, {"status": old}, {"status": status}, note)


def _dims(payment):
    point = Session.get(Point, payment.point_id) if payment.point_id else None
    dims = organization.dims_for_point(point)
    if payment.merchant_id:
        dims["merchant_id"] = payment.merchant_id
    if payment.payer_id:
        dims["customer_id"] = payment.payer_id
    return dims


def _confirm(payment, actor, source, key=None, payload=None):
    """Confirmation unique : applique les effets métier et émet l'événement comptable."""
    if payment.status == "confirmed":
        return False
    if payment.status in FINAL:
        raise Conflict("Ce paiement est clôturé et ne peut plus être confirmé.")
    if not _event(payment, "confirmed", source, actor, key, payload):
        return False
    payment.status, payment.confirmed_at = "confirmed", utcnow()
    payment.confirmed_by_id = getattr(actor, "id", None)
    _apply(payment, actor)
    emit("payment.confirmed", payment.id, reference=payment.reference, amount=payment.amount, method=payment.method,
         purpose=payment.purpose, dims=_dims(payment))
    audit(actor, "payment.confirmed", "payment", payment.id, after={"source": source, "amount": payment.amount})
    return True


def _apply(payment, actor):
    if payment.purpose == "sale" and payment.sale_id:
        from . import sales
        sales.apply_payment(Session.get(Sale, payment.sale_id), payment.amount)
    elif payment.purpose == "order" and payment.order_id:
        from . import orders
        order = Session.get(Order, payment.order_id)
        if confirmed_total(order_id=order.id) >= order.total:
            orders.mark_paid(order, actor)
    elif payment.purpose == "merchant_repayment":
        from . import merchants
        merchants.apply_repayment(payment)
    elif payment.purpose == "credit_repayment":
        from . import credit
        credit.apply_repayment(payment)


def confirmed_total(order_id=None, sale_id=None):
    q = select(Payment).where(Payment.status == "confirmed")
    q = q.where(Payment.order_id == order_id) if order_id else q.where(Payment.sale_id == sale_id)
    return sum((p.amount - p.refunded_amount for p in Session.scalars(q)), Decimal("0"))


def create(actor, purpose, amount, method, point_id=None, sale=None, order=None, merchant_id=None, loan_id=None,
           payer_id=None, transaction_ref="", proof="", note=""):
    if method not in METHODS:
        raise DomainError("Moyen de paiement invalide.")
    amount = money(amount)
    if amount <= 0:
        raise DomainError("Montant invalide.")
    ref = (transaction_ref or "").strip()[:80] or None
    point = Session.get(Point, point_id) if point_id else None
    if method in MOBILE:
        if not ref:
            raise DomainError("La référence de transaction Wave / Orange Money est obligatoire.")
        if Session.scalar(select(Payment.id).where(Payment.method == method, Payment.transaction_ref == ref)):
            raise Conflict("Cette référence de transaction a déjà été utilisée.")
        destination = (point.wave_account if method == "wave" else point.orange_money_account) if point else ""
        if point and not destination:
            raise DomainError(f"Aucun compte {METHODS[method]} n'est configuré pour ce point.")
    else:
        destination = ""
    pay = Payment(reference=next_number("PAY"), purpose=purpose, point_id=point_id, order_id=getattr(order, "id", None),
                  sale_id=getattr(sale, "id", None), merchant_id=merchant_id, loan_id=loan_id, payer_id=payer_id,
                  amount=amount, method=method, status="initiated", transaction_ref=ref,
                  destination_account=destination or "", proof=proof or "", created_by_id=getattr(actor, "id", None),
                  note=(note or "")[:255])
    Session.add(pay)
    try:
        Session.flush()
    except IntegrityError:
        raise Conflict("Cette référence de transaction a déjà été utilisée.")
    _event(pay, "initiated", "point", actor)
    if method == "cash":
        _confirm(pay, actor, "point")
    elif method in MOBILE:
        set_status(pay, "under_review", actor, "point")
        if point:
            reviewers = [u.id for u in organization.quartier_managers(point.quartier_id)]
            notify_many(reviewers, "payment", f"Paiement {METHODS[method]} à vérifier",
                        f"{pay.reference} — {amount} FCFA — réf. {ref}", link="/gestion/paiements?statut=under_review")
    return pay


# ------------------------------------------------------------------ encaissements au point
def pay_sale(actor, sale, method, amount=None, transaction_ref="", proof=""):
    access.require_point(actor, sale.point_id, ("owner", "quartier_manager", "point_manager"))
    if sale.status != "completed":
        raise DomainError("Vente annulée.")
    remaining = sale.total - confirmed_total(sale_id=sale.id) - pending_total(sale_id=sale.id)
    amount = money(amount) if amount not in (None, "") else remaining
    if amount <= 0 or amount > remaining:
        raise DomainError(f"Montant invalide : reste à payer {remaining} FCFA.")
    if method == "credit":
        from . import credit
        loan = credit.grant_for_purchase(actor, sale.customer, amount, sale=sale)
        pay = create(actor, "sale", amount, "credit", point_id=sale.point_id, sale=sale, payer_id=sale.customer_id,
                     loan_id=loan.id)
        _confirm(pay, actor, "system")
        return pay
    if method == "gpu_wallet":
        raise DomainError("La rémunération GPU se mobilise depuis l'espace client.")
    return create(actor, "sale", amount, method, point_id=sale.point_id, sale=sale, payer_id=sale.customer_id,
                  transaction_ref=transaction_ref, proof=proof)


def pay_order(actor, order, method, transaction_ref="", proof="", loan_days=None):
    """Paiement d'une commande au point (§9.4) ou, pour le client, via sa rémunération GPU."""
    if order.status != "awaiting_payment":
        raise DomainError("La commande n'attend pas de paiement.")
    remaining = order.total - confirmed_total(order_id=order.id) - pending_total(order_id=order.id)
    if remaining <= 0:
        raise DomainError("Un paiement couvrant la commande est déjà en cours de vérification.")
    if method == "gpu_wallet":
        access.require(actor.id == order.customer_id, "Seul le client peut utiliser sa rémunération GPU.")
        from . import gpu
        pay = create(actor, "order", remaining, "gpu_wallet", point_id=order.point_id, order=order, payer_id=actor.id)
        gpu.debit_for_payment(actor, pay)
        _confirm(pay, actor, "system")
        return pay
    access.require_point(actor, order.point_id, ("owner", "quartier_manager", "point_manager"))
    if method == "credit":
        from . import credit
        loan = credit.grant_for_purchase(actor, order.customer, remaining, order=order, days=loan_days)
        pay = create(actor, "order", remaining, "credit", point_id=order.point_id, order=order,
                     payer_id=order.customer_id, loan_id=loan.id)
        _confirm(pay, actor, "system")
        return pay
    return create(actor, "order", remaining, method, point_id=order.point_id, order=order, payer_id=order.customer_id,
                  transaction_ref=transaction_ref, proof=proof)


def pending_total(order_id=None, sale_id=None):
    q = select(Payment).where(Payment.status.in_(("initiated", "pending", "under_review")))
    q = q.where(Payment.order_id == order_id) if order_id else q.where(Payment.sale_id == sale_id)
    return sum((p.amount for p in Session.scalars(q)), Decimal("0"))


# ------------------------------------------------------------------ vérification / webhook
def review(actor, payment, approve, note=""):
    """Validation par un responsable habilité, jamais par la personne qui a saisi le paiement."""
    payment = Session.scalar(lock_row(select(Payment).where(Payment.id == payment.id)))
    if payment.status != "under_review":
        raise DomainError("Ce paiement n'est pas en vérification.")
    if payment.point_id:
        access.require(access.can_manage_point(actor, payment.point_id, REVIEW_ROLES), "Paiement hors de votre périmètre.")
    else:
        access.require(access.is_global(actor, "owner", "accountant"), "Accès refusé.")
    if payment.created_by_id == actor.id:
        raise Forbidden("Un paiement doit être vérifié par une autre personne que celle qui l'a saisi.")
    if approve:
        if len((note or "").strip()) < 3:
            raise DomainError("Indiquez comment le paiement a été vérifié (relevé, capture, appel…).")
        _confirm(payment, actor, "review", payload={"note": note})
    else:
        set_status(payment, "refused", actor, "review", note or "Refusé")
        _after_refusal(payment, actor)
    return payment


def _after_refusal(payment, actor):
    if payment.purpose == "sale" and payment.point_id:
        notify_many([u.id for u in organization.point_managers(payment.point_id)], "payment",
                    f"Paiement {payment.reference} refusé", "La vente reste à encaisser.")


def _secret(provider):
    return current_app.config.get("WAVE_WEBHOOK_SECRET" if provider == "wave" else "ORANGE_MONEY_WEBHOOK_SECRET") or ""


def verify_signature(provider, body, signature):
    secret = _secret(provider)
    if not secret:
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, (signature or "").strip().lower())


def webhook(provider, data):
    """Confirmation serveur à serveur (corps signé HMAC vérifié par l'appelant)."""
    if provider not in MOBILE:
        raise NotFound("Prestataire inconnu.")
    ref = str(data.get("transaction_ref") or data.get("id") or "").strip()
    event_id = str(data.get("event_id") or ref)
    payment = Session.scalar(lock_row(select(Payment).where(Payment.method == provider, Payment.transaction_ref == ref)))
    if not payment:
        raise NotFound("Transaction inconnue.")
    status = (data.get("status") or "").lower()
    if status in ("succeeded", "success", "confirmed", "completed"):
        if money(data.get("amount")) != payment.amount:
            set_status(payment, "under_review", None, "webhook", "Montant notifié différent du montant attendu")
            return payment
        account = str(data.get("account") or "").strip()
        if account and payment.destination_account and account.lstrip("+") != payment.destination_account.lstrip("+"):
            set_status(payment, "under_review", None, "webhook", "Compte destinataire différent")
            return payment
        _confirm(payment, None, "webhook", key=f"{provider}:{event_id}:confirmed", payload={"ref": ref})
    elif status in ("failed", "refused", "cancelled"):
        if payment.status != "confirmed" and _event(payment, "refused", "webhook", key=f"{provider}:{event_id}:refused"):
            payment.status = "refused"
            _after_refusal(payment, None)
    return payment


# ------------------------------------------------------------------ remboursements
def refund(actor, payment, amount, reason, key):
    payment = Session.scalar(lock_row(select(Payment).where(Payment.id == payment.id)))
    if Session.scalar(select(Refund.id).where(Refund.idempotency_key == key)):
        return None
    if payment.status != "confirmed":
        raise DomainError("Seul un paiement confirmé peut être remboursé.")
    amount = money(amount)
    if amount <= 0 or amount > payment.amount - payment.refunded_amount:
        raise DomainError("Montant de remboursement invalide.")
    if payment.point_id:
        access.require(access.can_manage_point(actor, payment.point_id, REVIEW_ROLES), "Remboursement non autorisé.")
    rf = Refund(payment_id=payment.id, amount=amount, reason=(reason or "")[:255], actor_id=actor.id, idempotency_key=key)
    Session.add(rf)
    payment.refunded_amount += amount
    if payment.refunded_amount >= payment.amount:
        set_status(payment, "refunded", actor, "review", reason)
    if payment.method == "gpu_wallet":
        from . import gpu
        gpu.recredit_refund(payment, amount, rf.idempotency_key)
    if payment.method == "credit" and payment.loan_id:
        from . import credit
        credit.cancel_loan_amount(payment.loan_id, amount)
    if payment.sale_id:
        sale = Session.get(Sale, payment.sale_id)
        sale.amount_paid = money(sale.amount_paid - amount)
        sale.payment_status = "paid" if sale.amount_paid >= sale.total else ("partial" if sale.amount_paid > 0 else "unpaid")
    emit("payment.refunded", rf.id, reference=payment.reference, amount=amount, method=payment.method,
         purpose=payment.purpose, dims=_dims(payment))
    audit(actor, "payment.refunded", "payment", payment.id, after={"amount": amount}, reason=reason)
    return rf


# ------------------------------------------------------------------ consultation
def get(payment_id, user):
    pay = Session.get(Payment, payment_id)
    if not pay:
        raise NotFound("Paiement introuvable.")
    if pay.payer_id == user.id:
        return pay
    if pay.point_id:
        access.require(access.can_manage_point(user, pay.point_id) or access.is_global(user, "owner", "accountant"),
                       "Paiement hors de votre périmètre.")
    else:
        access.require(access.is_global(user, "owner", "accountant"), "Paiement hors de votre périmètre.")
    return pay


def for_order(order_id):
    return Session.scalars(select(Payment).where(Payment.order_id == order_id).order_by(Payment.created_at)).all()


def for_sale(sale_id):
    return Session.scalars(select(Payment).where(Payment.sale_id == sale_id).order_by(Payment.created_at)).all()


def for_staff(user, status=None, point_id=None, since=None, limit=300):
    q = select(Payment).order_by(Payment.created_at.desc()).limit(limit)
    if status:
        q = q.where(Payment.status == status)
    if point_id:
        q = q.where(Payment.point_id == point_id)
    if since:
        q = q.where(Payment.created_at >= since)
    ids = access.point_ids_in_scope(user)
    if ids is not None:
        if not ids:
            return []
        q = q.where(Payment.point_id.in_(ids))
    return Session.scalars(q).all()
