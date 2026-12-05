"""Service Procurement : fournisseurs, factures d'achat, lots, coûts, paiements, avances (§6, §16.3, §19.5)."""
from decimal import Decimal

from sqlalchemy import select

from ..db import Session, lock_row
from ..models import (CashAdvance, Packaging, Product, PurchaseExpense, PurchaseInvoice, PurchaseLine, StockLocation,
                      Supplier, SupplierPayment, Lot, User)
from ..utils import DomainError, NotFound, clean_email, clean_phone, money, qty, utcnow
from . import access, catalog, inventory
from .common import audit, emit, next_number

ZERO = Decimal("0")
EXPENSE_KINDS = {"transport": "Transport", "manutention": "Manutention", "conditionnement": "Conditionnement",
                 "autre": "Autres frais"}
SOURCES = {"caisse_centrale": "Caisse centrale", "banque": "Banque", "wave": "Wave (compte société)"}


def _require_buyer(actor, department_id=None):
    if department_id:
        access.require(access.scope_covers(actor, "department", department_id, access.SUPPLY_ROLES),
                       "Approvisionnement réservé à la direction et au gérant du département.")
    else:
        access.require(access.has_role(actor, *access.SUPPLY_ROLES),
                       "Approvisionnement réservé à la direction et aux gérants de département.")


# ------------------------------------------------------------------ fournisseurs
def create_supplier(actor, form):
    _require_buyer(actor)
    name = (form.get("name") or "").strip()[:160]
    if len(name) < 2:
        raise DomainError("Nom du fournisseur invalide.")
    email = (form.get("email") or "").strip()
    sup = Supplier(name=name, phone=clean_phone(form.get("phone")), email=clean_email(email) if email else "",
                   address=(form.get("address") or "").strip()[:255], notes=(form.get("notes") or "").strip())
    Session.add(sup)
    Session.flush()
    audit(actor, "supplier.created", "supplier", sup.id, after={"name": name})
    return sup


def suppliers():
    return Session.scalars(select(Supplier).where(Supplier.active.is_(True)).order_by(Supplier.name)).all()


# ------------------------------------------------------------------ factures d'achat
def create_invoice(actor, supplier_id, location_id, invoice_date, supplier_reference="", notes=""):
    sup = Session.get(Supplier, supplier_id or "")
    loc = Session.get(StockLocation, location_id or "")
    if not sup:
        raise NotFound("Fournisseur introuvable.")
    if not loc or loc.kind != "central":
        raise DomainError("Les achats entrent dans un dépôt central.")
    _require_buyer(actor, loc.department_id)
    inv = PurchaseInvoice(number=next_number("ACH"), supplier_id=sup.id, location_id=loc.id,
                          invoice_date=invoice_date, supplier_reference=(supplier_reference or "")[:60],
                          notes=notes or "", created_by_id=actor.id)
    Session.add(inv)
    Session.flush()
    audit(actor, "purchase.invoice_created", "purchase_invoice", inv.id, after={"supplier": sup.id})
    emit("purchase.invoice.created", inv.id, number=inv.number, supplier_id=sup.id)
    return inv


def _editable(actor, inv):
    if inv.status != "draft":
        raise DomainError("Facture validée : elle ne peut plus être modifiée.")
    _require_buyer(actor, inv.location.department_id)


def add_line(actor, inv, form):
    """Ligne : conditionnement × quantité par conditionnement = quantité normalisée (§6.3)."""
    _editable(actor, inv)
    product = catalog.get(form.get("product_id"))
    pkg = Session.get(Packaging, form.get("packaging_id")) if form.get("packaging_id") else None
    if pkg and pkg.product_id != product.id:
        raise DomainError("Conditionnement incohérent avec le produit.")
    pack_count = qty(form.get("pack_count"), "Nombre de conditionnements")
    per_pack = pkg.factor if pkg else qty(form.get("qty_per_pack") or 1, "Quantité par conditionnement")
    label = pkg.name if pkg else ((form.get("packaging_label") or "").strip() or product.stock_unit)
    price = money(form.get("price_per_pack"))
    if price <= 0:
        raise DomainError("Prix d'achat invalide.")
    line = PurchaseLine(invoice_id=inv.id, position=len(inv.lines), product_id=product.id, packaging_label=label[:60],
                        pack_count=pack_count, qty_per_pack=per_pack, total_qty=(pack_count * per_pack),
                        price_per_pack=price, line_total=money(pack_count * price),
                        lot_ref=(form.get("lot_ref") or "").strip()[:40], notes=(form.get("notes") or "")[:255])
    for cat in ("direct", "transformer", "reseller"):
        value = form.get(f"{cat}_price")
        if value not in (None, ""):
            setattr(line, f"new_{cat}_price", money(value))
    Session.add(line)
    Session.flush()
    _recompute(inv)
    return line


def remove_line(actor, inv, line_id):
    _editable(actor, inv)
    line = Session.get(PurchaseLine, line_id)
    if not line or line.invoice_id != inv.id:
        raise NotFound("Ligne introuvable.")
    inv.lines.remove(line)
    Session.flush()
    _recompute(inv)


def add_expense(actor, inv, kind, amount, label=""):
    _editable(actor, inv)
    if kind not in EXPENSE_KINDS:
        raise DomainError("Type de frais invalide.")
    amount = money(amount)
    if amount <= 0:
        raise DomainError("Montant des frais invalide.")
    Session.add(PurchaseExpense(invoice_id=inv.id, kind=kind, amount=amount, label=(label or "")[:120]))
    Session.flush()
    Session.refresh(inv)
    _recompute(inv)


def _recompute(inv):
    """Répartit les frais au prorata du coût des lignes et calcule le coût unitaire (§6.4)."""
    Session.refresh(inv)
    goods = sum((l.line_total for l in inv.lines), ZERO)
    expenses = sum((e.amount for e in inv.expenses), ZERO)
    remaining = expenses
    for i, line in enumerate(inv.lines):
        share = remaining if i == len(inv.lines) - 1 else (money(expenses * line.line_total / goods) if goods else ZERO)
        remaining -= share
        line.allocated_expenses = share
        line.unit_cost = ((line.line_total + share) / line.total_qty).quantize(Decimal("0.0001")) \
            if line.total_qty else ZERO
    inv.goods_total, inv.expenses_total, inv.total = goods, expenses, goods + expenses


def validate_invoice(actor, inv, documents=None):
    """Validation unique (verrou + état) : lots, entrées de stock, coût moyen, prix, événement comptable."""
    inv = Session.scalar(lock_row(select(PurchaseInvoice).where(PurchaseInvoice.id == inv.id)))
    if inv.status == "validated":
        return inv, False  # rejouée : aucune double entrée de stock (§6.5)
    _editable(actor, inv)
    if not inv.lines:
        raise DomainError("Ajoutez au moins une ligne.")
    _recompute(inv)
    for line in inv.lines:
        product = line.product
        lot = Lot(product_id=product.id, purchase_line_id=line.id, lot_ref=line.lot_ref or f"{inv.number}-{line.position + 1}",
                  quantity=line.total_qty, unit_cost=line.unit_cost, supplier_id=inv.supplier_id)
        Session.add(lot)
        Session.flush()
        inventory.receive_into_cost(product, line.total_qty, line.unit_cost)
        inventory.move(product, line.total_qty, "supplier_in", actor, destination=inv.location, unit_cost=line.unit_cost,
                       reference=("purchase_invoice", inv.id), lot_id=lot.id, idempotency_key=f"pi:{line.id}")
        new_prices = {c: getattr(line, f"new_{c}_price") for c in ("direct", "transformer", "reseller")}
        if any(v is not None for v in new_prices.values()):
            catalog.set_prices(actor, product, {k: v for k, v in new_prices.items() if v is not None},
                               reason=f"Facture d'achat {inv.number}")
    inv.status, inv.validated_at, inv.validated_by_id = "validated", utcnow(), actor.id
    if documents:
        inv.documents = list(inv.documents or []) + documents
    dims = {"department_id": inv.location.department_id, "supplier_id": inv.supplier_id}
    emit("purchase.invoice.validated", inv.id, number=inv.number, goods_total=inv.goods_total,
         expenses_total=inv.expenses_total, total=inv.total, location_kind="central", dims=dims)
    emit("stock.increased", inv.id, location_id=inv.location_id,
         lines=[{"product_id": l.product_id, "quantity": l.total_qty, "unit_cost": l.unit_cost} for l in inv.lines])
    audit(actor, "purchase.invoice_validated", "purchase_invoice", inv.id, after={"total": inv.total})
    return inv, True


def cancel_invoice(actor, inv, reason):
    _editable(actor, inv)
    inv.status = "cancelled"
    audit(actor, "purchase.invoice_cancelled", "purchase_invoice", inv.id, reason=reason)


def pay_supplier(actor, inv, amount, source, reference="", advance_id=None):
    """Paiement fournisseur depuis une trésorerie ou une avance à justifier (rapprochement §16.3)."""
    _require_buyer(actor, inv.location.department_id)
    if inv.status != "validated":
        raise DomainError("Validez la facture avant de la régler.")
    amount = money(amount)
    if amount <= 0 or amount > inv.total - inv.amount_paid:
        raise DomainError("Montant invalide (supérieur au reste dû ?).")
    advance = None
    if source == "avance":
        advance = Session.scalar(lock_row(select(CashAdvance).where(CashAdvance.id == (advance_id or ""))))
        if not advance or advance.status != "open":
            raise DomainError("Avance introuvable ou déjà soldée.")
        if advance.remaining < amount:
            raise DomainError("Le montant dépasse le reliquat de l'avance.")
        advance.amount_used += amount
    elif source not in SOURCES:
        raise DomainError("Source de paiement invalide.")
    pay = SupplierPayment(invoice_id=inv.id, amount=amount, source=source, cash_advance_id=getattr(advance, "id", None),
                          reference=(reference or "")[:80], actor_id=actor.id)
    Session.add(pay)
    inv.amount_paid += amount
    Session.flush()
    emit("supplier.payment.recorded", pay.id, amount=amount, source=source, invoice=inv.number,
         dims={"department_id": inv.location.department_id, "supplier_id": inv.supplier_id})
    audit(actor, "supplier.paid", "purchase_invoice", inv.id, after={"amount": amount, "source": source})
    return pay


def invoices(user, status=None, supplier_id=None):
    q = select(PurchaseInvoice).order_by(PurchaseInvoice.created_at.desc()).limit(300)
    if status:
        q = q.where(PurchaseInvoice.status == status)
    if supplier_id:
        q = q.where(PurchaseInvoice.supplier_id == supplier_id)
    deps = access.department_ids_in_scope(user, ("department_manager", "owner", "accountant"))
    items = Session.scalars(q).all()
    return [i for i in items if deps is None or i.location.department_id in deps]


def get_invoice(invoice_id, user):
    inv = Session.get(PurchaseInvoice, invoice_id)
    if not inv:
        raise NotFound("Facture introuvable.")
    deps = access.department_ids_in_scope(user, ("department_manager", "owner", "accountant"))
    access.require(deps is None or inv.location.department_id in deps, "Facture hors de votre périmètre.")
    return inv


# ------------------------------------------------------------------ avances à justifier (§16.3)
def issue_advance(actor, form, proof=""):
    department_id = form.get("department_id") or None
    _require_buyer(actor, department_id)
    amount = money(form.get("amount"))
    if amount <= 0:
        raise DomainError("Montant invalide.")
    source = form.get("source")
    if source not in SOURCES:
        raise DomainError("Source invalide.")
    purpose = (form.get("purpose") or "").strip()
    if len(purpose) < 5:
        raise DomainError("Indiquez le motif du retrait.")
    beneficiary = Session.get(User, form.get("beneficiary_id") or actor.id) or actor
    adv = CashAdvance(number=next_number("AV"), department_id=department_id, beneficiary_id=beneficiary.id,
                      source=source, amount=amount, purpose=purpose,
                      planned_supplier_id=form.get("planned_supplier_id") or None, proof=proof or "",
                      created_by_id=actor.id)
    Session.add(adv)
    Session.flush()
    emit("cash.advance.issued", adv.id, amount=amount, source=source, number=adv.number,
         dims={"department_id": department_id} if department_id else {})
    audit(actor, "advance.issued", "cash_advance", adv.id, after={"amount": amount, "source": source})
    return adv


def settle_advance(actor, adv, returned, return_to):
    """Solde l'avance : le reliquat est reversé et identifié ; rien ne disparaît (§16.3)."""
    adv = Session.scalar(lock_row(select(CashAdvance).where(CashAdvance.id == adv.id)))
    _require_buyer(actor, adv.department_id)
    if adv.status != "open":
        raise DomainError("Avance déjà soldée.")
    returned = money(returned)
    if returned != adv.remaining:
        raise DomainError(f"Le reliquat à reverser est de {adv.remaining} FCFA : il doit être reversé ou "
                          "justifié par une dépense avant de solder l'avance.")
    if return_to not in SOURCES:
        raise DomainError("Compte de reversement invalide.")
    adv.amount_returned = returned
    adv.status, adv.settled_at = "settled", utcnow()
    if returned > 0:
        emit("cash.advance.returned", adv.id, amount=returned, target=return_to, number=adv.number,
             dims={"department_id": adv.department_id} if adv.department_id else {})
    audit(actor, "advance.settled", "cash_advance", adv.id, after={"returned": returned})
    return adv


def advances(user, status=None):
    q = select(CashAdvance).order_by(CashAdvance.created_at.desc()).limit(200)
    if status:
        q = q.where(CashAdvance.status == status)
    deps = access.department_ids_in_scope(user, ("department_manager", "owner", "accountant"))
    return [a for a in Session.scalars(q) if deps is None or a.department_id in deps or a.beneficiary_id == user.id]


def central_locations(user):
    locs = Session.scalars(select(StockLocation).where(StockLocation.kind == "central",
                                                       StockLocation.active.is_(True))).all()
    deps = access.department_ids_in_scope(user, access.SUPPLY_ROLES)
    return [l for l in locs if deps is None or l.department_id in deps]


def products_for_purchase():
    return Session.scalars(select(Product).where(Product.archived.is_(False)).order_by(Product.name)).all()

