"""Service Credit : programme de crédit des clients directs (§15, §19.12).

- plafond initial 5 000 FCFA, incréments de 5 000, maximum 150 000 ;
- durée de chaque prêt ≤ 45 jours, échéance précise à la minute ;
- 3 remboursements consécutifs complets et à l'heure → éligible ; augmentation sur demande validée ;
- retard : compte rouge ; chaque période de 15 jours après l'échéance → −5 000 (plancher 5 000) ;
  une période supplémentaire à 5 000 → crédit bloqué (distinct de l'état du compte utilisateur) ;
- un remboursement intégral avant blocage régularise sans restaurer l'ancien plafond.
"""
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..db import Session, lock_row
from ..models import CreditAccount, LimitHistory, LimitIncreaseRequest, Loan, LoanRepayment, User
from ..utils import Conflict, DomainError, NotFound, money, utcnow
from . import access, identity
from .common import audit, emit, next_number, notify, notify_many

INITIAL = Decimal("5000")
STEP = Decimal("5000")
MAXIMUM = Decimal("150000")
MAX_DAYS = 45
PERIOD = timedelta(days=15)
STREAK_FOR_INCREASE = 3
STATUSES = {"ok": "À jour", "late": "En retard", "blocked": "Bloqué"}
GRANT_ROLES = ("owner", "quartier_manager", "point_manager")


def account_for(user, create=True):
    acc = Session.scalar(select(CreditAccount).where(CreditAccount.user_id == user.id))
    if acc is None and create:
        try:
            with Session.begin_nested():
                acc = CreditAccount(user_id=user.id, limit=INITIAL)
                Session.add(acc)
                Session.flush()
        except IntegrityError:
            acc = Session.scalar(select(CreditAccount).where(CreditAccount.user_id == user.id))
    return acc


def outstanding(acc):
    return Decimal(Session.scalar(select(func.coalesce(func.sum(Loan.amount - Loan.repaid_amount), 0))
                                  .where(Loan.account_id == acc.id, Loan.status != "repaid")) or 0)


def available(acc):
    if acc.status != "ok":
        return Decimal("0")
    return max(Decimal("0"), money(acc.limit - outstanding(acc)))


def grant_for_purchase(actor, customer, amount, order=None, sale=None, days=None, terms=""):
    """Octroi d'un prêt pour financer un achat au point (le client est présent)."""
    if customer is None:
        raise DomainError("Le crédit exige un client identifié.")
    if customer.commercial_category != "direct":
        raise DomainError("Le programme de crédit concerne les clients directs.")
    if customer.state != "active":
        raise DomainError("Le compte du client n'est pas opérationnel.")
    point_id = (order or sale).point_id
    access.require_point(actor, point_id, GRANT_ROLES)
    aff = identity.current_affiliation(customer)
    access.require(aff is not None and aff.point_id == point_id, "Le client n'est pas rattaché à ce point.")
    acc = Session.scalar(lock_row(select(CreditAccount).where(CreditAccount.id == account_for(customer).id)))
    amount = money(amount)
    if acc.status == "blocked":
        raise DomainError("Crédit bloqué pour ce client.")
    if acc.status == "late":
        raise DomainError("Le client a un crédit en retard : aucun nouveau prêt avant régularisation.")
    if amount <= 0 or amount > available(acc):
        raise DomainError(f"Montant supérieur au crédit disponible ({available(acc)} FCFA).")
    days = int(days or MAX_DAYS)
    if not 1 <= days <= MAX_DAYS:
        raise DomainError(f"La durée d'un prêt est comprise entre 1 et {MAX_DAYS} jours.")
    now = utcnow().replace(microsecond=0)
    loan = Loan(number=next_number("PRT"), account_id=acc.id, order_id=getattr(order, "id", None), amount=amount,
                duration_days=days, granted_at=now, due_at=now + timedelta(days=days), terms=(terms or "")[:2000],
                granted_by_id=actor.id)
    Session.add(loan)
    Session.flush()
    notify(customer.id, "credit", f"Prêt {loan.number} accordé",
           f"{amount} FCFA à rembourser au plus tard le {loan.due_at:%d/%m/%Y à %H:%M} (UTC).", link="/compte/credit")
    audit(actor, "credit.loan_granted", "loan", loan.id, after={"amount": amount, "days": days})
    emit("credit.loan.granted", loan.id, amount=amount, due_at=loan.due_at, customer_id=customer.id)
    return loan


def record_repayment(actor, customer, amount, method, point_id, transaction_ref="", proof=""):
    from . import payments
    access.require_point(actor, point_id, GRANT_ROLES)
    acc = account_for(customer)
    loan = Session.scalar(select(Loan).where(Loan.account_id == acc.id, Loan.status != "repaid")
                          .order_by(Loan.due_at))
    if not loan:
        raise DomainError("Aucun prêt en cours.")
    amount = money(amount)
    if amount <= 0 or amount > outstanding(acc):
        raise DomainError(f"Montant invalide : dette restante {outstanding(acc)} FCFA.")
    if method not in ("cash", "wave", "orange_money"):
        raise DomainError("Moyen de paiement invalide.")
    return payments.create(actor, "credit_repayment", amount, method, point_id=point_id, loan_id=loan.id,
                           payer_id=customer.id, transaction_ref=transaction_ref, proof=proof)


def apply_repayment(payment):
    """Affecté au prêt le plus ancien ; seul un remboursement intégral et à l'heure compte (§15.3)."""
    loan = Session.get(Loan, payment.loan_id)
    acc = Session.scalar(lock_row(select(CreditAccount).where(CreditAccount.id == loan.account_id)))
    remaining = Decimal(payment.amount)
    now = utcnow()
    loans = Session.scalars(select(Loan).where(Loan.account_id == acc.id, Loan.status != "repaid")
                            .order_by(Loan.due_at)).all()
    for ln in loans:
        if remaining <= 0:
            break
        part = min(remaining, ln.remaining)
        ln.repaid_amount += part
        remaining -= part
        Session.add(LoanRepayment(loan_id=ln.id, payment_id=payment.id, amount=part))
        if ln.remaining <= 0:
            ln.status, ln.repaid_at = "repaid", now
            ln.on_time = now <= ln.due_at  # une minute de retard invalide la série
            acc.on_time_streak = acc.on_time_streak + 1 if ln.on_time else 0
    if acc.status == "late" and not Session.scalar(select(Loan.id).where(Loan.account_id == acc.id,
                                                                         Loan.status == "late")):
        acc.status, acc.delinquency_periods = "ok", 0  # régularisé : le plafond réduit est conservé (§15.6)
        notify(acc.user_id, "credit", "Crédit régularisé", f"Votre plafond est de {acc.limit} FCFA.")
    if acc.on_time_streak >= STREAK_FOR_INCREASE and acc.limit < MAXIMUM:
        notify(acc.user_id, "credit", "Vous pouvez demander une augmentation de plafond",
               "Trois remboursements consécutifs complets et dans les délais.", link="/compte/credit",
               dedup_key=f"credit-eligible:{acc.id}:{acc.limit}")


def cancel_loan_amount(loan_id, amount):
    """Remboursement d'un achat financé à crédit : la dette correspondante est annulée."""
    loan = Session.get(Loan, loan_id)
    if not loan:
        return
    loan.amount = money(max(Decimal("0"), loan.amount - Decimal(amount)))
    if loan.remaining <= 0 and loan.status != "repaid":
        loan.status, loan.repaid_at, loan.on_time = "repaid", utcnow(), None  # ni succès ni échec


def request_increase(user):
    acc = account_for(user)
    if acc.status != "ok":
        raise DomainError("Régularisez votre crédit avant de demander une augmentation.")
    if acc.on_time_streak < STREAK_FOR_INCREASE:
        raise DomainError("Trois remboursements consécutifs, complets et dans les délais sont nécessaires.")
    if acc.limit >= MAXIMUM:
        raise DomainError("Vous avez atteint le plafond maximal du programme.")
    if Session.scalar(select(LimitIncreaseRequest.id).where(LimitIncreaseRequest.subject_type == "credit",
                                                            LimitIncreaseRequest.subject_id == acc.id,
                                                            LimitIncreaseRequest.status == "pending")):
        raise Conflict("Une demande est déjà en cours d'examen.")
    req = LimitIncreaseRequest(subject_type="credit", subject_id=acc.id, requested_by_id=user.id)
    Session.add(req)
    aff = identity.current_affiliation(user)
    if aff:
        from . import organization
        notify_many([u.id for u in organization.quartier_managers(aff.point.quartier_id)], "credit",
                    "Demande d'augmentation de crédit", user.display_name, link="/gestion/credit")
    return req


def decide_increase(actor, req, approve, note=""):
    acc = Session.scalar(lock_row(select(CreditAccount).where(CreditAccount.id == req.subject_id)))
    user = Session.get(User, acc.user_id)
    aff = identity.current_affiliation(user)
    access.require(access.is_global(actor) or (aff and access.can_manage_point(
        actor, aff.point_id, ("quartier_manager", "commune_manager", "department_manager"))),
        "Décision réservée au responsable de quartier ou à la direction.")
    if req.status != "pending":
        raise DomainError("Demande déjà traitée.")
    if approve:
        if acc.on_time_streak < STREAK_FOR_INCREASE or acc.status != "ok":
            raise DomainError("Le client n'est plus éligible.")
        _set_limit(acc, min(acc.limit + STEP, MAXIMUM), actor, note or "Augmentation après 3 remboursements conformes")
        acc.on_time_streak = 0
    req.status, req.reviewed_by_id, req.reviewed_at, req.note = ("approved" if approve else "rejected"), actor.id, \
        utcnow(), (note or "")[:255]
    notify(acc.user_id, "credit", f"Augmentation {'accordée' if approve else 'refusée'}",
           f"Plafond : {acc.limit} FCFA.", link="/compte/credit")
    audit(actor, "credit.increase_decided", "credit_account", acc.id, after={"approved": approve, "limit": acc.limit})
    return req


def _set_limit(acc, new, actor, reason):
    Session.add(LimitHistory(subject_type="credit", subject_id=acc.id, old_limit=acc.limit, new_limit=new,
                             reason=reason[:255], actor_id=getattr(actor, "id", None)))
    acc.limit = new


def run_delinquency(now=None):
    """Tâche quotidienne (et rejouable) : retards, rétrogradations, blocage (§15.5, §15.7).

    Le nombre de périodes est recalculé depuis l'échéance contractuelle du prêt le plus ancien :
    rejouer la tâche n'applique jamais deux fois la même sanction.
    """
    now = now or utcnow()
    stats = {"late": 0, "downgraded": 0, "blocked": 0}
    for loan in Session.scalars(select(Loan).where(Loan.status == "active", Loan.due_at < now)):
        loan.status = "late"
        acc = Session.get(CreditAccount, loan.account_id)
        acc.on_time_streak = 0
        if acc.status == "ok":
            acc.status = "late"
            stats["late"] += 1
            notify(acc.user_id, "credit", "Crédit en retard",
                   f"Le prêt {loan.number} n'est pas intégralement remboursé. Votre compte de crédit est en rouge.",
                   link="/compte/credit", dedup_key=f"loan-late:{loan.id}")
    for acc in Session.scalars(select(CreditAccount).where(CreditAccount.status == "late")):
        oldest = Session.scalar(select(func.min(Loan.due_at)).where(Loan.account_id == acc.id, Loan.status == "late"))
        if oldest is None:
            continue
        periods = int((now - oldest) / PERIOD)
        while acc.delinquency_periods < periods and acc.status == "late":
            acc.delinquency_periods += 1
            if acc.limit > INITIAL:
                _set_limit(acc, max(INITIAL, acc.limit - STEP), None,
                           f"Rétrogradation : période de retard n°{acc.delinquency_periods}")
                stats["downgraded"] += 1
            else:
                acc.status, acc.blocked_at = "blocked", now
                Session.add(LimitHistory(subject_type="credit", subject_id=acc.id, old_limit=acc.limit,
                                         new_limit=acc.limit, reason="Blocage du crédit (§15.7)"))
                stats["blocked"] += 1
                notify(acc.user_id, "credit", "Crédit bloqué",
                       "Votre crédit est bloqué. Votre compte utilisateur reste actif.", link="/compte/credit")
        if acc.status == "late" and periods:
            notify(acc.user_id, "credit", "Plafond de crédit réduit", f"Nouveau plafond : {acc.limit} FCFA.",
                   link="/compte/credit", dedup_key=f"credit-period:{acc.id}:{periods}")
    return stats


def loans(acc):
    return Session.scalars(select(Loan).where(Loan.account_id == acc.id).order_by(Loan.granted_at.desc())).all()


def limit_history(acc):
    return Session.scalars(select(LimitHistory).where(LimitHistory.subject_type == "credit",
                                                      LimitHistory.subject_id == acc.id)
                           .order_by(LimitHistory.created_at.desc())).all()


def pending_increases(user):
    reqs = Session.scalars(select(LimitIncreaseRequest).where(LimitIncreaseRequest.subject_type == "credit",
                                                              LimitIncreaseRequest.status == "pending")).all()
    result = []
    for r in reqs:
        acc = Session.get(CreditAccount, r.subject_id)
        aff = identity.current_affiliation(acc.user)
        if access.is_global(user) or (aff and access.can_manage_point(user, aff.point_id, access.MANAGERS)):
            result.append((r, acc))
    return result


def accounts_in_scope(user):
    accs = Session.scalars(select(CreditAccount).order_by(CreditAccount.created_at.desc())).all()
    if access.is_global(user, "owner", "accountant"):
        return accs
    ids = access.point_ids_in_scope(user) or set()
    return [a for a in accs if (aff := identity.current_affiliation(a.user)) and aff.point_id in ids]


def get_account(account_id):
    acc = Session.get(CreditAccount, account_id)
    if not acc:
        raise NotFound("Compte de crédit introuvable.")
    return acc


# ------------------------------------------------------------------ « Nouveau crédit » (Gestion → Crédit client)
def candidates(user, limit=200):
    """Ventes et commandes impayées des points gérés par `user`, d'un client direct opérationnel : ce qu'un crédit
    peut financer (§15 : un prêt finance toujours un achat). Retourne [(réf, libellé, reste dû)]."""
    from ..models import Order, Sale
    from . import payments
    point_ids = access.point_ids_in_scope(user, GRANT_ROLES)
    out = []
    q = select(Sale).where(Sale.status == "completed", Sale.payment_status != "paid", Sale.customer_id.isnot(None))
    if point_ids is not None:
        q = q.where(Sale.point_id.in_(point_ids or [""]))
    for sale in Session.scalars(q.order_by(Sale.created_at.desc()).limit(limit)):
        c = sale.customer
        if c is None or c.commercial_category != "direct" or c.state != "active":
            continue
        rest = sale.total - payments.confirmed_total(sale_id=sale.id) - payments.pending_total(sale_id=sale.id)
        if rest > 0:
            out.append((f"sale:{sale.id}", f"Vente {sale.number} — {c.display_name}", rest))
    q = select(Order).where(Order.status == "awaiting_payment")
    if point_ids is not None:
        q = q.where(Order.point_id.in_(point_ids or [""]))
    for order in Session.scalars(q.order_by(Order.created_at.desc()).limit(limit)):
        c = order.customer
        if c is None or c.commercial_category != "direct" or c.state != "active":
            continue
        rest = order.total - payments.confirmed_total(order_id=order.id) - payments.pending_total(order_id=order.id)
        if rest > 0:
            out.append((f"order:{order.id}", f"Commande {order.number} — {c.display_name}", rest))
    return out


def grant(actor, ref, amount=None, days=None):
    """Octroie un crédit sur une vente ou une commande impayée (paiement « à crédit », contrôles de §15)."""
    from ..models import Order, Sale
    from . import payments
    kind, _, obj_id = (ref or "").partition(":")
    if kind == "sale":
        sale = Session.get(Sale, obj_id)
        if sale is None:
            raise NotFound("Vente introuvable.")
        return payments.pay_sale(actor, sale, "credit", amount, loan_days=days)
    if kind == "order":
        order = Session.get(Order, obj_id)
        if order is None:
            raise NotFound("Commande introuvable.")
        return payments.pay_order(actor, order, "credit", loan_days=days)
    raise DomainError("Choisissez la vente ou la commande à financer.")
