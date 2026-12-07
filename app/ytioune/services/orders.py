"""Service Orders : panier, commandes des clients directs, machine d'états (§9, §20, §19.7).

Paiement, préparation et remise sont des événements distincts : une commande payée n'est jamais
considérée comme retirée, et la remise exige un paiement confirmé.
"""
from decimal import Decimal

from sqlalchemy import select

from ..db import Session, lock_row
from ..models import CartItem, Order, OrderLine, OrderStatusHistory, Point, StockLocation, StockReservation, Transfer
from ..utils import Conflict, DomainError, NotFound, money, qty
from . import access, catalog, identity, inventory, organization
from .common import audit, emit, next_number, notify, notify_many

STATUSES = {
    "draft": "Brouillon", "submitted": "Transmise", "pending_review": "En examen", "approved": "Validée",
    "rejected": "Refusée", "preparing": "En préparation", "ready_for_dispatch": "Prête à expédier",
    "in_transit": "En acheminement", "received_at_point": "Reçue au point", "awaiting_payment": "En attente de paiement",
    "paid": "Payée", "ready_for_pickup": "Disponible au retrait", "collected": "Retirée", "cancelled": "Annulée",
    "refunded": "Remboursée",
}
# Transitions autorisées (§20). Les transitions financières sont pilotées par le service Payments.
TRANSITIONS = {
    "submitted": ("pending_review", "approved", "rejected", "cancelled"),
    "pending_review": ("approved", "rejected", "cancelled"),
    "approved": ("preparing", "cancelled"),
    "preparing": ("ready_for_dispatch", "cancelled"),
    "ready_for_dispatch": ("in_transit", "cancelled"),
    "in_transit": ("received_at_point",),
    "received_at_point": ("awaiting_payment",),
    "awaiting_payment": ("paid", "cancelled"),
    "paid": ("ready_for_pickup", "refunded"),
    "ready_for_pickup": ("collected", "refunded"),
}
OPEN_STATUSES = ("submitted", "pending_review", "approved", "preparing", "ready_for_dispatch", "in_transit",
                 "received_at_point", "awaiting_payment", "paid", "ready_for_pickup")
CANCEL_BY_CUSTOMER = ("submitted", "pending_review")


# ------------------------------------------------------------------ panier
def cart(user):
    return Session.scalars(select(CartItem).where(CartItem.user_id == user.id)).all()


def cart_total(user):
    items = cart(user)
    return sum((money(catalog.price_for_user(i.product, user) * i.quantity) for i in items), Decimal("0")), items


def set_cart(user, product_id, quantity):
    product = catalog.get(product_id)
    if not product.available or product.archived:
        raise DomainError("Ce produit n'est pas disponible à la commande.")
    quantity = qty(quantity, allow_zero=True)
    item = Session.scalar(select(CartItem).where(CartItem.user_id == user.id, CartItem.product_id == product.id))
    if quantity == 0:
        if item:
            Session.delete(item)
        return None
    if item is None:
        item = CartItem(user_id=user.id, product_id=product.id, quantity=quantity)
        Session.add(item)
    else:
        item.quantity = quantity
    return item


def add_to_cart(user, product_id, quantity):
    current = Session.scalar(select(CartItem.quantity).where(CartItem.user_id == user.id,
                                                             CartItem.product_id == product_id)) or 0
    return set_cart(user, product_id, Decimal(current) + qty(quantity))


# ------------------------------------------------------------------ commande
def place_order(user, note="", idempotency_key=None):
    """Valide le panier : prix et catégorie figés côté serveur, rattachement au point du client (§9.1)."""
    if user.state != "active":
        raise DomainError("Complétez votre profil et vérifiez votre téléphone avant de commander.")
    if idempotency_key:
        prev = Session.scalar(select(Order).where(Order.idempotency_key == idempotency_key))
        if prev:
            return prev
    aff = identity.current_affiliation(user)
    if not aff:
        raise DomainError("Votre compte n'est rattaché à aucun point de distribution.")
    items = cart(user)
    if not items:
        raise DomainError("Votre panier est vide.")
    order = Order(number=next_number("CMD"), customer_id=user.id, point_id=aff.point_id,
                  category=user.commercial_category, note=(note or "")[:1000], idempotency_key=idempotency_key)
    Session.add(order)
    Session.flush()
    total = Decimal("0")
    for item in items:
        if not item.product.available:
            raise DomainError(f"« {item.product.name} » n'est plus disponible.")
        price = item.product.price_for(order.category)
        if price <= 0:
            raise DomainError(f"Prix non défini pour « {item.product.name} ».")
        line_total = money(price * item.quantity)
        Session.add(OrderLine(order_id=order.id, product_id=item.product_id, name=item.product.name,
                              quantity=item.quantity, unit_price=price, line_total=line_total))
        total += line_total
        Session.delete(item)
    order.total = total
    _history(order, "draft", "submitted", user)
    emit("order.submitted", order.id, number=order.number, total=total, point_id=order.point_id)
    notify_many([u.id for u in organization.point_managers(order.point_id)], "order",
                f"Nouvelle commande {order.number}", f"Montant : {total} FCFA", link=f"/gestion/commandes/{order.id}")
    return order


def _history(order, old, new, actor, note=""):
    Session.add(OrderStatusHistory(order_id=order.id, old_status=old, new_status=new,
                                   actor_id=getattr(actor, "id", None), note=(note or "")[:255]))
    order.status = new


def transition(order, new_status, actor, note=""):
    """Unique point de changement d'état : refuse toute transition non prévue."""
    if new_status not in TRANSITIONS.get(order.status, ()):
        raise DomainError(f"Transition impossible : {STATUSES.get(order.status)} → {STATUSES.get(new_status)}.")
    old = order.status
    _history(order, old, new_status, actor, note)
    audit(actor, f"order.{new_status}", "order", order.id, {"status": old}, {"status": new_status}, note)
    emit(f"order.{new_status}", order.id, number=order.number, total=order.total, point_id=order.point_id)
    return order


def _lock(order_id):
    order = Session.scalar(lock_row(select(Order).where(Order.id == order_id)))
    if not order:
        raise NotFound("Commande introuvable.")
    return order


def _staff_check(actor, order, roles=("owner", "department_manager", "commune_manager", "quartier_manager",
                                      "point_manager")):
    access.require_point(actor, order.point_id, roles)


def review(actor, order, decision, note=""):
    """Examen par le responsable du point : vérification du stock général et réservation (§9.2, §9.3)."""
    order = _lock(order.id)
    _staff_check(actor, order)
    if decision == "reject":
        if not (note or "").strip():
            raise DomainError("Indiquez le motif du refus (ou proposez une alternative).")
        transition(order, "rejected", actor, note)
        notify(order.customer_id, "order", f"Commande {order.number} refusée", note, link=f"/compte/commandes/{order.id}")
        return order
    if decision == "review":
        return transition(order, "pending_review", actor, note)
    point = Session.get(Point, order.point_id)
    # Le point n'a pas de stock propre : la commande est servie par le stock de son quartier (chaîne verticale).
    source = organization.quartier_location(point.quartier_id)
    if source is None:
        raise DomainError("Aucun stock de quartier pour ce point.")
    for line in order.lines:
        stock_qty = line.quantity * line.product.sale_factor
        if inventory.available(source.id, line.product_id) < stock_qty:
            raise DomainError(f"Stock du quartier insuffisant pour « {line.product.name} » : demandez un réassort "
                              "à la commune ou proposez une alternative au client.")
        inventory.reserve(order.id, line.product, source, stock_qty)
    order.source_location_id = source.id
    transition(order, "approved", actor, note)
    notify_many([u.id for u in organization.quartier_managers(point.quartier_id)], "order",
                f"Commande {order.number} à préparer", f"Ravitaillez le point {point.name} depuis le stock du quartier.",
                link=f"/gestion/commandes/{order.id}")
    notify(order.customer_id, "order", f"Commande {order.number} validée", "Elle est en cours de préparation.",
           link=f"/compte/commandes/{order.id}")
    return order


def adjust_line(actor, order, line_id, new_quantity, note):
    """Modification proposée avant validation (produit partiellement indisponible, §9.2)."""
    order = _lock(order.id)
    _staff_check(actor, order)
    if order.status not in ("submitted", "pending_review"):
        raise DomainError("La commande ne peut plus être modifiée.")
    line = next((l for l in order.lines if l.id == line_id), None)
    if not line:
        raise NotFound("Ligne introuvable.")
    new_quantity = qty(new_quantity, allow_zero=True)
    if new_quantity > line.quantity:
        raise DomainError("On ne peut que réduire une quantité commandée.")
    before = line.quantity
    if new_quantity == 0:
        order.lines.remove(line)
    else:
        line.quantity, line.line_total = new_quantity, money(line.unit_price * new_quantity)
    order.total = sum((l.line_total for l in order.lines), Decimal("0"))
    if not order.lines:
        transition(order, "rejected", actor, note or "Aucun produit disponible")
    audit(actor, "order.line_adjusted", "order", order.id, {"qty": before}, {"qty": new_quantity}, note)
    notify(order.customer_id, "order", f"Commande {order.number} modifiée", note or "Quantité ajustée.",
           link=f"/compte/commandes/{order.id}")
    return order


def start_preparation(actor, order):
    order = _lock(order.id)
    _require_depot(actor, order)
    return transition(order, "preparing", actor)


def ready_for_dispatch(actor, order):
    order = _lock(order.id)
    _require_depot(actor, order)
    return transition(order, "ready_for_dispatch", actor)


def _require_depot(actor, order):
    """Préparation et expédition : le responsable du quartier qui ravitaille ce point."""
    point = Session.get(Point, order.point_id)
    access.require(access.has_role(actor, "quartier_manager", "owner") and
                   access.scope_covers(actor, "quartier", point.quartier_id, ("quartier_manager", "owner")),
                   "Le ravitaillement du point revient au responsable de son quartier (ou au propriétaire).")


def dispatch(actor, order):
    """Prélève le stock réservé et l'achemine vers le point (transfert via transit)."""
    order = _lock(order.id)
    _require_depot(actor, order)
    if order.status != "ready_for_dispatch":
        raise DomainError("La commande doit être prête à expédier.")
    source = Session.get(StockLocation, order.source_location_id)
    dest = organization.location_for_point(order.point_id)
    items = [(l.product, l.quantity * l.product.sale_factor) for l in order.lines]
    tr = inventory.ship(actor, source, dest, items, note=f"Commande {order.number}", order_id=order.id,
                        reserved_order=True)
    for res in Session.scalars(select(StockReservation).where(
            StockReservation.order_id == order.id, StockReservation.status == "active")):
        res.status = "consumed"
    transition(order, "in_transit", actor, tr.number)
    return order, tr


def confirm_reception(actor, order, transfer=None):
    """Le responsable du point confirme la réception ; le client est informé (§9.3)."""
    order = _lock(order.id)
    _staff_check(actor, order)
    if order.status != "in_transit":
        raise DomainError("La commande n'est pas en acheminement.")
    tr = transfer or Session.scalar(select(Transfer).where(Transfer.order_id == order.id,
                                                                     Transfer.status == "in_transit"))
    if tr is not None:
        inventory.receive(actor, tr)
        short = [l for l in tr.lines if (l.received_quantity or 0) < l.quantity]
        if short:
            raise Conflict("Réception incomplète : traitez l'écart avant de proposer la commande au retrait.")
    transition(order, "received_at_point", actor)
    transition(order, "awaiting_payment", actor)
    notify(order.customer_id, "order", f"Commande {order.number} disponible au point",
           f"Présentez-vous au point pour payer {order.total} FCFA et retirer vos produits.",
           link=f"/compte/commandes/{order.id}", email=True)
    return order


def mark_paid(order, actor=None):
    """Appelé par le service Payments quand le paiement est confirmé (jamais par l'interface)."""
    if order.status == "awaiting_payment":
        transition(order, "paid", actor, "Paiement confirmé")
        transition(order, "ready_for_pickup", actor)
        notify(order.customer_id, "order", f"Paiement reçu — commande {order.number}",
               "Vos produits peuvent être retirés.", link=f"/compte/commandes/{order.id}")


def hand_over(actor, order):
    """Remise au client : exige un paiement confirmé ; crée la vente et sa facture (§9.4)."""
    from . import sales
    order = _lock(order.id)
    _staff_check(actor, order, ("owner", "quartier_manager", "point_manager"))
    if order.status != "ready_for_pickup":
        raise DomainError("La commande doit être payée et disponible au retrait avant la remise.")
    sale = sales.sale_from_order(actor, order)
    order.sale_id = sale.id
    transition(order, "collected", actor, f"Vente {sale.number}")
    return order, sale


def cancel(actor, order, reason):
    order = _lock(order.id)
    is_customer = actor.id == order.customer_id
    if is_customer:
        if order.status not in CANCEL_BY_CUSTOMER:
            raise DomainError("Cette commande ne peut plus être annulée par le client.")
    else:
        _staff_check(actor, order)
    if order.status in ("paid", "ready_for_pickup"):
        raise DomainError("Commande payée : passez par un remboursement.")
    inventory.release_reservations(order.id)
    transition(order, "cancelled", actor, reason)
    if not is_customer:
        notify(order.customer_id, "order", f"Commande {order.number} annulée", reason or "")
    return order


def refund(actor, order, reason):
    """Remboursement d'une commande payée non retirée (le paiement est remboursé séparément)."""
    from . import payments
    order = _lock(order.id)
    _staff_check(actor, order, ("owner", "quartier_manager", "commune_manager", "department_manager"))
    if order.status not in ("paid", "ready_for_pickup"):
        raise DomainError("Seule une commande payée et non retirée peut être remboursée.")
    for pay in payments.for_order(order.id):
        if pay.status == "confirmed":
            payments.refund(actor, pay, pay.amount - pay.refunded_amount, reason, key=f"order-refund:{order.id}:{pay.id}")
    transition(order, "refunded", actor, reason)
    return order


# ------------------------------------------------------------------ consultation
def get(order_id, user):
    order = Session.get(Order, order_id)
    if not order:
        raise NotFound("Commande introuvable.")
    if order.customer_id != user.id:
        access.require(access.can_manage_point(user, order.point_id) or access.is_global(user, "owner", "accountant")
                       or _depot_access(user, order), "Commande hors de votre périmètre.")
    return order


def _depot_access(user, order):
    point = Session.get(Point, order.point_id)
    return access.scope_covers(user, "department", organization.department_of_point(point), ("department_manager",))


def for_customer(user):
    return Session.scalars(select(Order).where(Order.customer_id == user.id).order_by(Order.created_at.desc())).all()


def for_staff(user, status=None, limit=300):
    q = select(Order).order_by(Order.created_at.desc()).limit(limit)
    if status == "open":
        q = q.where(Order.status.in_(OPEN_STATUSES))
    elif status:
        q = q.where(Order.status == status)
    ids = access.point_ids_in_scope(user)
    if ids is not None:
        if not ids:
            return []
        q = q.where(Order.point_id.in_(ids))
    return Session.scalars(q).all()
