"""Service Sales : ventes au point, ventes issues des commandes, factures (§9.5, §12, §19.8).

Une vente directe n'est possible que sur un stock physiquement disponible et enregistré au point.
Le prix est toujours déterminé par le serveur selon la catégorie commerciale.
"""
from decimal import Decimal
from urllib.parse import quote

from flask import current_app
from sqlalchemy import select

from ..db import Session, lock_row
from ..models import InvoiceEvent, Point, Product, Sale, SaleLine, SalesInvoice, StockLocation, User
from ..utils import DomainError, NotFound, clean_phone, money, qty, token
from . import access, catalog, inventory, mailer, organization
from .common import audit, emit, next_number

DISCOUNT_ROLES = ("owner", "department_manager", "commune_manager", "quartier_manager")


def _invoice(sale, actor):
    inv = SalesInvoice(number=next_number("FAC"), sale_id=sale.id, access_token=token(24),
                       status="paid" if sale.payment_status == "paid" else "issued")
    Session.add(inv)
    Session.flush()
    Session.add(InvoiceEvent(invoice_id=inv.id, kind="issued", actor_id=getattr(actor, "id", None)))
    return inv


def _build_lines(actor, sale, items, category, location):
    """items : [(product, quantité en unités de vente)] → lignes, sorties de stock et coût."""
    subtotal, cost_total = Decimal("0"), Decimal("0")
    for product, quantity in items:
        quantity = qty(quantity)
        stock_qty = quantity * product.sale_factor
        mv = inventory.move(product, stock_qty, "sale", actor, source=location, reference=("sale", sale.id))
        unit_cost = (Decimal(mv.unit_cost) * product.sale_factor).quantize(Decimal("0.0001"))
        # Prix lot par lot, le plus ancien d'abord ; la part hors lot au prix courant du produit.
        allocations = getattr(mv, "lot_allocations", [])
        factor = product.sale_factor or Decimal("1")
        lotted = sum((q for _, q in allocations), Decimal("0"))
        amount = sum((lot.price_for(category) * q / factor for lot, q in allocations), Decimal("0"))
        amount += product.price_for(category) * (stock_qty - lotted) / factor
        if any(lot.price_for(category) <= 0 for lot, _ in allocations) or \
                (stock_qty > lotted and product.price_for(category) <= 0):
            raise DomainError(f"Prix non défini pour « {product.name} ».")
        line_total = money(amount)
        price = money(line_total / quantity)
        Session.add(SaleLine(sale_id=sale.id, product_id=product.id, name=product.name, quantity=quantity,
                             unit_price=price, line_total=line_total, unit_cost=unit_cost))
        subtotal += line_total
        cost_total += unit_cost * quantity
    return subtotal, money(cost_total)


def point_sale(actor, point_id, items, customer_id=None, customer_name="", customer_phone="", discount=0,
               idempotency_key=None):
    """Achat immédiat au point. items : [(product_id | code, quantité)] (§9.5, §12.2)."""
    access.require_point(actor, point_id, ("owner", "quartier_manager", "point_manager"))
    if idempotency_key:
        prev = Session.scalar(select(Sale).where(Sale.idempotency_key == idempotency_key))
        if prev:
            return prev, False
    point = Session.get(Point, point_id)
    if not point or not point.active:
        raise NotFound("Point introuvable ou inactif.")
    location = organization.location_for_point(point.id)
    customer = Session.get(User, customer_id) if customer_id else None
    category = customer.commercial_category if customer else "direct"
    resolved = []
    for ref, quantity in items:
        product = Session.get(Product, ref) or catalog.find_by_code(ref)
        if not product:
            raise NotFound(f"Produit introuvable : {ref}")
        resolved.append((product, quantity))
    if not resolved:
        raise DomainError("Ajoutez au moins un produit.")
    discount = money(discount)
    if discount and not access.has_role(actor, *DISCOUNT_ROLES):
        raise DomainError("Seul un responsable de quartier ou supérieur peut accorder une réduction.")
    sale = Sale(number=next_number("VTE"), channel="point", location_id=location.id, point_id=point.id,
                customer_id=getattr(customer, "id", None),
                customer_name=(customer.display_name if customer else (customer_name or "").strip())[:120],
                customer_phone=clean_phone(customer.phone if customer else customer_phone),
                category=category, subtotal=0, total=0, idempotency_key=idempotency_key, created_by_id=actor.id)
    Session.add(sale)
    Session.flush()
    subtotal, cost = _build_lines(actor, sale, resolved, category, location)
    if discount < 0 or discount > subtotal:
        raise DomainError("Réduction invalide.")
    sale.subtotal, sale.discount, sale.total, sale.cost_total = subtotal, discount, subtotal - discount, cost
    Session.flush()
    _invoice(sale, actor)
    emit("sale.completed", sale.id, number=sale.number, total=sale.total, cost=cost, channel="point",
         location_kind="point", dims={**organization.dims_for_point(point), "customer_id": sale.customer_id})
    audit(actor, "sale.created", "sale", sale.id, after={"total": sale.total, "point": point.id})
    return sale, True


def sale_from_order(actor, order):
    """Vente constatée à la remise d'une commande payée : prix figés de la commande (§7.3, §9.4)."""
    from . import payments
    location = organization.location_for_point(order.point_id)
    sale = Sale(number=next_number("VTE"), channel="order", location_id=location.id, point_id=order.point_id,
                order_id=order.id, customer_id=order.customer_id, customer_name=order.customer.display_name[:120],
                customer_phone=order.customer.phone, category=order.category, subtotal=order.total, total=order.total,
                created_by_id=actor.id, idempotency_key=f"order-sale:{order.id}")
    Session.add(sale)
    Session.flush()
    cost = Decimal("0")
    for line in order.lines:
        mv = inventory.move(line.product, line.quantity * line.product.sale_factor, "delivery", actor, source=location,
                            reference=("order", order.id))
        unit_cost = (Decimal(mv.unit_cost) * line.product.sale_factor).quantize(Decimal("0.0001"))
        Session.add(SaleLine(sale_id=sale.id, product_id=line.product_id, name=line.name, quantity=line.quantity,
                             unit_price=line.unit_price, line_total=line.line_total, unit_cost=unit_cost))
        cost += unit_cost * line.quantity
    sale.cost_total = money(cost)
    paid = Decimal("0")
    for pay in payments.for_order(order.id):
        if pay.status == "confirmed":
            pay.sale_id = sale.id
            paid += pay.amount - pay.refunded_amount
    sale.amount_paid = paid
    sale.payment_status = "paid" if paid >= sale.total else ("partial" if paid else "unpaid")
    Session.flush()
    _invoice(sale, actor)
    point = Session.get(Point, order.point_id)
    emit("sale.completed", sale.id, number=sale.number, total=sale.total, cost=sale.cost_total, channel="order",
         location_kind="point", dims={**organization.dims_for_point(point), "customer_id": order.customer_id})
    return sale


def apply_payment(sale, amount):
    sale.amount_paid = money(Decimal(sale.amount_paid or 0) + Decimal(amount))
    sale.payment_status = "paid" if sale.amount_paid >= sale.total else ("partial" if sale.amount_paid > 0 else "unpaid")
    if sale.invoice and sale.payment_status == "paid" and sale.invoice.status == "issued":
        sale.invoice.status = "paid"
        Session.add(InvoiceEvent(invoice_id=sale.invoice.id, kind="paid"))


def cancel(actor, sale, reason):
    """Annulation par contre-passation : stock réintégré, paiements remboursés, écriture inverse."""
    from . import payments
    sale = Session.scalar(lock_row(select(Sale).where(Sale.id == sale.id)))
    access.require(sale.point_id and access.can_manage_point(actor, sale.point_id, DISCOUNT_ROLES),
                   "L'annulation d'une vente revient au responsable de quartier ou à la direction.")
    if sale.status == "cancelled":
        raise DomainError("Vente déjà annulée.")
    if sale.channel != "point":
        raise DomainError("Une vente issue de commande se traite par un retour.")
    if len((reason or "").strip()) < 5:
        raise DomainError("Indiquez le motif de l'annulation.")
    location = Session.get(StockLocation, sale.location_id)
    for line in sale.lines:
        inventory.move(line.product, line.quantity * line.product.sale_factor, "return", actor, destination=location,
                       unit_cost=(Decimal(line.unit_cost) / line.product.sale_factor).quantize(Decimal("0.0001")),
                       reference=("sale", sale.id), reason=reason)
    for pay in payments.for_sale(sale.id):
        if pay.status == "confirmed" and pay.amount > pay.refunded_amount:
            payments.refund(actor, pay, pay.amount - pay.refunded_amount, reason, key=f"sale-cancel:{pay.id}")
        elif pay.status in ("initiated", "pending", "under_review"):
            payments.set_status(pay, "cancelled", actor, "review", reason)
    sale.status = "cancelled"
    if sale.invoice:
        sale.invoice.status = "cancelled"
        Session.add(InvoiceEvent(invoice_id=sale.invoice.id, kind="cancelled", detail=reason[:255], actor_id=actor.id))
    emit("sale.cancelled", sale.id, number=sale.number, total=sale.total, cost=sale.cost_total, location_kind="point",
         dims=organization.dims_for_point(sale.point))
    audit(actor, "sale.cancelled", "sale", sale.id, before={"status": "completed"}, after={"status": "cancelled"},
          reason=reason)
    return sale


# ------------------------------------------------------------------ factures
def invoice_url(inv):
    base = current_app.config.get("PUBLIC_BASE_URL") or ""
    return f"{base}/facture/{inv.access_token}"


def send_invoice_email(actor, inv, email=None):
    """L'envoi ne modifie jamais l'état financier de la facture (§12.5)."""
    target = (email or (inv.sale.customer.email if inv.sale.customer else "") or "").strip()
    if not target:
        raise DomainError("Aucune adresse email pour ce client.")
    mailer.send_email(target, f"Facture {inv.number} — Yessal-Gui", "receipt", invoice=inv, sale=inv.sale,
                      link=invoice_url(inv), text=f"Votre facture {inv.number} : {invoice_url(inv)}")
    Session.add(InvoiceEvent(invoice_id=inv.id, kind="sent_email", detail=target[:255], actor_id=actor.id))


def whatsapp_link(actor, inv, phone=None):
    """Lien wa.me pré-rempli (aucune API tierce ni secret) ; l'envoi est historisé."""
    phone = clean_phone(phone or inv.sale.customer_phone)
    if not phone:
        raise DomainError("Aucun numéro WhatsApp pour ce client.")
    digits = "".join(c for c in phone if c.isdigit())
    text = f"Yessal-Gui — facture {inv.number} : {inv.sale.total} FCFA. Consultez-la : {invoice_url(inv)}"
    Session.add(InvoiceEvent(invoice_id=inv.id, kind="sent_whatsapp", detail=phone, actor_id=actor.id))
    return f"https://wa.me/{digits}?text={quote(text)}"


def invoice_by_token(tok):
    inv = Session.scalar(select(SalesInvoice).where(SalesInvoice.access_token == (tok or "")))
    if not inv:
        raise NotFound("Facture introuvable.")
    return inv


# ------------------------------------------------------------------ consultation
def get(sale_id, user):
    sale = Session.get(Sale, sale_id)
    if not sale:
        raise NotFound("Vente introuvable.")
    if sale.customer_id == user.id:
        return sale
    if sale.point_id:
        access.require(access.can_manage_point(user, sale.point_id) or access.is_global(user, "owner", "accountant"),
                       "Vente hors de votre périmètre.")
    else:
        from . import merchants
        m = merchants.get_by_id(sale.merchant_id)
        access.require(merchants.can_view(user, m), "Vente hors de votre périmètre.")
    return sale


def for_staff(user, point_id=None, since=None, limit=300):
    q = select(Sale).order_by(Sale.created_at.desc()).limit(limit)
    if point_id:
        q = q.where(Sale.point_id == point_id)
    if since:
        q = q.where(Sale.created_at >= since)
    ids = access.point_ids_in_scope(user)
    if ids is not None:
        if not ids:
            return []
        q = q.where(Sale.point_id.in_(ids))
    return Session.scalars(q).all()


def for_customer(user):
    return Session.scalars(select(Sale).where(Sale.customer_id == user.id).order_by(Sale.created_at.desc())).all()

