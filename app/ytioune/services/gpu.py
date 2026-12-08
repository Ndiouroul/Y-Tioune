"""Allocation de GPU et rémunération (readme_cons §5.1, modèle Y-Shops).

- l'utilisateur déclare les GPU de sa machine qu'il met à disposition de Workshop Cloud ;
- seules les contributions reconnues par Workshop Cloud (appel serveur à serveur authentifié,
  référence unique = idempotence) créditent le compte de rémunération ;
- ce compte est distinct de la comptabilité métier ; il peut régler une commande ou être retiré
  (Wave / Orange Money) ; un retrait échoué est intégralement recrédité.
"""
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..db import Session, lock_row
from ..models import GpuAllocation, User, WalletEntry, Withdrawal
from ..utils import DomainError, NotFound, clean_phone, money, utcnow
from . import access
from .common import audit, emit, notify

MIN_WITHDRAWAL = Decimal("1000")
WITHDRAWAL_METHODS = {"wave": "Wave", "orange_money": "Orange Money"}
KINDS = {"contribution": "Contribution GPU", "payment_deduction": "Paiement d'une commande",
         "withdrawal": "Retrait", "withdrawal_reversal": "Retrait échoué (recrédité)", "refund": "Remboursement"}


def balance(user_id):
    return money(Session.scalar(select(func.coalesce(func.sum(WalletEntry.amount), 0))
                                .where(WalletEntry.user_id == user_id)) or 0)


def _entry(user_id, kind, amount, reference, details=None):
    try:
        with Session.begin_nested():
            e = WalletEntry(user_id=user_id, kind=kind, amount=money(amount), reference=reference[:80],
                            details=details or {})
            Session.add(e)
            Session.flush()
        return e, True
    except IntegrityError:
        return Session.scalar(select(WalletEntry).where(WalletEntry.reference == reference[:80])), False


def _lock_user(user_id):
    """Sérialise les débits d'un même portefeuille (pas de double dépense concurrente)."""
    return Session.scalar(lock_row(select(User).where(User.id == user_id)))


# ------------------------------------------------------------------ ressources mises à disposition
def register(user, form):
    name = (form.get("device_name") or "").strip()[:80]
    if len(name) < 2:
        raise DomainError("Nommez la machine.")
    try:
        vram = int(form.get("vram_gb") or 0)
        hours = int(form.get("hours_per_day") or 0)
    except ValueError:
        raise DomainError("Valeurs invalides.")
    if not 1 <= vram <= 1024 or not 1 <= hours <= 24:
        raise DomainError("Mémoire GPU (1 à 1024 Go) ou disponibilité (1 à 24 h/jour) invalide.")
    if Session.scalar(select(func.count()).select_from(GpuAllocation).where(
            GpuAllocation.user_id == user.id, GpuAllocation.status != "revoked")) >= 10:
        raise DomainError("Nombre maximal de machines atteint.")
    alloc = GpuAllocation(user_id=user.id, device_name=name, gpu_model=(form.get("gpu_model") or "")[:80],
                          vram_gb=vram, hours_per_day=hours)
    Session.add(alloc)
    Session.flush()
    emit("gpu.allocation.registered", alloc.id, user_id=user.id, vram_gb=vram, hours_per_day=hours)
    audit(user, "gpu.allocation_registered", "gpu_allocation", alloc.id, after={"device": name})
    return alloc


def set_allocation_status(user, alloc_id, status):
    alloc = Session.get(GpuAllocation, alloc_id or "")
    if not alloc or alloc.user_id != user.id:
        raise NotFound("Ressource introuvable.")
    if status not in ("active", "paused", "revoked") or alloc.status == "revoked":
        raise DomainError("Action invalide.")
    alloc.status = status
    emit("gpu.allocation.updated", alloc.id, user_id=user.id, status=status)
    return alloc


def allocations(user):
    return Session.scalars(select(GpuAllocation).where(GpuAllocation.user_id == user.id)
                           .order_by(GpuAllocation.created_at.desc())).all()


# ------------------------------------------------------------------ crédits Workshop Cloud (serveur à serveur)
def credit_contribution(reference, user_id, amount, details=None):
    if not reference or len(reference) > 80:
        raise DomainError("Référence invalide.")
    amount = money(amount)
    if amount <= 0 or amount > Decimal("1000000"):
        raise DomainError("Montant invalide.")
    user = Session.get(User, user_id or "")
    if not user:
        raise NotFound("Utilisateur inconnu.")
    entry, created = _entry(user.id, "contribution", amount, f"wc:{reference}", details)
    if created:
        notify(user.id, "gpu", "Rémunération GPU créditée", f"+{amount} FCFA", link="/compte/gpu")
        emit("gpu.contribution.credited", entry.id, user_id=user.id, amount=amount)
    return entry, created


def debit_for_payment(user, payment):
    _lock_user(user.id)
    if balance(user.id) < payment.amount:
        raise DomainError(f"Rémunération GPU insuffisante ({balance(user.id)} FCFA).")
    _entry(user.id, "payment_deduction", -payment.amount, f"pay:{payment.id}", {"payment": payment.reference})


def recredit_refund(payment, amount, key):
    _entry(payment.payer_id, "refund", amount, f"rf:{key}", {"payment": payment.reference})


# ------------------------------------------------------------------ retraits
def request_withdrawal(user, amount, method, phone):
    if method not in WITHDRAWAL_METHODS:
        raise DomainError("Moyen de retrait invalide.")
    amount = money(amount)
    if amount < MIN_WITHDRAWAL:
        raise DomainError(f"Retrait minimum : {MIN_WITHDRAWAL} FCFA.")
    phone = clean_phone(phone, required=True)
    _lock_user(user.id)
    if amount > balance(user.id):
        raise DomainError("Solde insuffisant.")
    wd = Withdrawal(user_id=user.id, amount=amount, method=method, phone=phone)
    Session.add(wd)
    Session.flush()
    _entry(user.id, "withdrawal", -amount, f"wd:{wd.id}", {"method": method})
    audit(user, "gpu.withdrawal_requested", "withdrawal", wd.id, after={"amount": amount, "method": method})
    return wd


def process_withdrawal(actor, wd_id, outcome, receipt="", note=""):
    access.require(access.is_global(actor, "owner", "accountant"), "Traitement réservé à la direction / comptabilité.")
    wd = Session.scalar(lock_row(select(Withdrawal).where(Withdrawal.id == (wd_id or ""))))
    if not wd:
        raise NotFound("Retrait introuvable.")
    if outcome == "transferring" and wd.status == "requested":
        wd.status = "transferring"
    elif outcome == "completed" and wd.status in ("requested", "transferring"):
        if not (receipt or "").strip():
            raise DomainError("Indiquez la référence du transfert.")
        wd.status, wd.receipt_number = "completed", receipt.strip()[:30]
    elif outcome == "failed" and wd.status in ("requested", "transferring"):
        wd.status = "failed"
        _entry(wd.user_id, "withdrawal_reversal", wd.amount, f"wdr:{wd.id}", {"note": note[:120]})
    else:
        raise DomainError("Transition de retrait invalide.")
    wd.note, wd.processed_by_id, wd.processed_at = (note or "")[:255], actor.id, utcnow()
    notify(wd.user_id, "gpu", f"Retrait {wd.amount} FCFA : {wd.status}", note or "", link="/compte/gpu")
    audit(actor, f"gpu.withdrawal_{wd.status}", "withdrawal", wd.id)
    return wd


def entries(user_id, limit=100):
    return Session.scalars(select(WalletEntry).where(WalletEntry.user_id == user_id)
                           .order_by(WalletEntry.created_at.desc()).limit(limit)).all()


def withdrawals(user=None, status=None):
    q = select(Withdrawal).order_by(Withdrawal.created_at.desc()).limit(300)
    if user is not None:
        q = q.where(Withdrawal.user_id == user.id)
    if status:
        q = q.where(Withdrawal.status == status)
    return Session.scalars(q).all()
