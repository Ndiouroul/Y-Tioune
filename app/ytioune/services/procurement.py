"""Service Procurement : fournisseurs, factures d'achat, lots, coûts, paiements, avances (§6, §16.3, §19.5)."""
from decimal import Decimal

from sqlalchemy import select

from ..db import Session, lock_row
from ..models import (CashAdvance, Packaging, Product, PurchaseExpense, PurchaseInvoice, PurchaseLine, StockLocation,
                      Supplier, SupplierPayment, Lot, Unit, User)
from ..utils import DomainError, NotFound, clean_email, clean_phone, money, qty, utcnow
from . import access, catalog, inventory
from .common import audit, emit, next_number, notify_owners

ZERO = Decimal("0")
EXPENSE_KINDS = {"transport": "Transport", "manutention": "Manutention", "conditionnement": "Conditionnement",
                 "autre": "Autres frais"}
SOURCES = {"caisse_centrale": "Caisse centrale", "banque": "Banque", "wave": "Wave (compte société)"}


def _require_buyer(actor, department_id=None):
    if department_id:
        # Le périmètre global du propriétaire ne suffit pas : il faut être gérant (ou sa secrétaire) du département.
        access.require(access.has_role(actor, *access.SUPPLY_ROLES) and
                       access.scope_covers(actor, "department", department_id, access.SUPPLY_ROLES),
                       "Approvisionnement réservé au propriétaire et au gérant de ce département.")
    else:
        access.require(access.has_role(actor, *access.SUPPLY_ROLES),
                       "Approvisionnement réservé au propriétaire et aux gérants de département.")


def can_approve(user):
    """Autoriser une sortie d'argent pour un achat : le propriétaire lui-même (ni secrétaire, ni compte système)."""
    return bool(user) and not getattr(user, "is_system", False) and not access.is_secretary(user) and (
        user.is_owner or any(r.role == "owner" and r.scope_type == "global" for r in access.active_roles(user)))


def require_approver(user):
    access.require(can_approve(user), "Seul le propriétaire autorise les sorties d'argent pour les achats.")


def _owner_ids():
    from ..models import RoleAssignment
    ids = set(Session.scalars(select(User.id).where(User.is_owner.is_(True), User.is_system.is_(False))))
    ids |= set(Session.scalars(select(RoleAssignment.user_id).where(
        RoleAssignment.role == "owner", RoleAssignment.status == "active", RoleAssignment.delegate_of_id.is_(None))))
    return ids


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


# Unités d'achat proposées (saisie libre possible) : la quantité par unité s'exprime en unité de vente.
PURCHASE_UNITS = ("Sac", "Carton", "Vrac", "Bidon", "Caisse", "Fût", "Paquet", "Palette", "Botte", "Panier")


def new_draft(actor):
    """« Nouvelle facture » : une facture vide et structurée s'ouvre aussitôt ; fournisseur, produits, frais et pièce
    s'ajoutent ensuite depuis la page. Un brouillon vide déjà ouvert par la même personne est repris."""
    locs = central_locations(actor)
    if not locs:
        raise DomainError("Aucun dépôt central dans votre périmètre : créez d'abord un département.")
    for inv in Session.scalars(select(PurchaseInvoice).where(PurchaseInvoice.created_by_id == actor.id,
                                                             PurchaseInvoice.status == "draft",
                                                             PurchaseInvoice.supplier_id.is_(None))):
        if not inv.lines and not inv.expenses:
            return inv
    _require_buyer(actor, locs[0].department_id)
    inv = PurchaseInvoice(number=next_number("ACH"), supplier_id=None, location_id=locs[0].id,
                          invoice_date=utcnow().date(), created_by_id=actor.id)
    Session.add(inv)
    Session.flush()
    audit(actor, "purchase.invoice_created", "purchase_invoice", inv.id)
    emit("purchase.invoice.created", inv.id, number=inv.number, supplier_id=None)
    return inv


def set_supplier(actor, inv, form):
    """Bouton « Ajouter fournisseur » : un fournisseur existant, ou un nouveau créé à la volée."""
    _editable(actor, inv)
    if (form.get("name") or "").strip():
        sup = create_supplier(actor, form)
    else:
        sup = Session.get(Supplier, form.get("supplier_id") or "")
        if not sup or not sup.active:
            raise NotFound("Fournisseur introuvable.")
    inv.supplier_id = sup.id
    audit(actor, "purchase.invoice_supplier", "purchase_invoice", inv.id, after={"supplier": sup.id})
    return sup


def set_details(actor, inv, form):
    """Dépôt de réception, date, référence du fournisseur, notes."""
    _editable(actor, inv)
    from ..accounting.ledger import parse_day
    loc = Session.get(StockLocation, form.get("location_id") or inv.location_id)
    if not loc or loc.kind != "central":
        raise DomainError("Les achats entrent dans un dépôt central.")
    _require_buyer(actor, loc.department_id)
    inv.location_id = loc.id
    inv.invoice_date = parse_day(form.get("invoice_date"), inv.invoice_date)
    inv.supplier_reference = (form.get("supplier_reference") or "").strip()[:60]
    inv.notes = (form.get("notes") or "").strip()[:2000]


def attach_document(actor, inv, key):
    """Photo ou PDF de la facture du fournisseur (plusieurs pièces possibles)."""
    if inv.status == "cancelled":
        raise DomainError("Facture annulée.")
    _require_buyer(actor, inv.location.department_id)
    if not key:
        raise DomainError("Choisissez une photo ou un PDF de la facture.")
    inv.documents = list(inv.documents or []) + [key]
    inv.ai_review = {}  # nouvelle pièce : nouvelle analyse par l'IA
    audit(actor, "purchase.invoice_document", "purchase_invoice", inv.id)


def _editable(actor, inv):
    if inv.status == "submitted":
        raise DomainError("Facture soumise au propriétaire : elle ne peut plus être modifiée.")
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
    pack_count = qty(form.get("pack_count"), "Nombre d'unités d'achat")
    label = pkg.name if pkg else ((form.get("packaging_label") or "").strip() or product.stock_unit)
    sale_unit = (form.get("sale_unit") or product.sale_unit).strip()
    if not Session.get(Unit, sale_unit):
        raise DomainError("Unité de vente inconnue.")
    if sale_unit != product.sale_unit:
        if not product.is_generic:
            raise DomainError(f"« {product.name} » se vend déjà en {product.sale_unit} : gardez cette unité de vente.")
        if any(l.product_id == product.id and l.sale_unit and l.sale_unit != sale_unit for l in inv.lines):
            raise DomainError("Ce produit figure déjà sur la facture avec une autre unité de vente.")
    if pkg:
        per_pack, stock_qty = pkg.factor, pack_count * pkg.factor
    else:
        # Quantité par unité d'achat exprimée en unité de vente (25 kg par sac, 30 pots par carton ; vrac : 1).
        per_pack = qty(form.get("qty_per_pack") or 1, "Quantité par unité d'achat")
        factor = product.sale_factor if sale_unit == product.sale_unit else Decimal("1")
        stock_qty = pack_count * per_pack * factor
    price = money(form.get("price_per_pack"))
    if price <= 0:
        raise DomainError("Prix d'achat invalide.")
    sale_prices = {}
    for cat, label_fr in (("direct", "particulier"), ("transformer", "professionnel direct"),
                          ("reseller", "professionnel revendeur")):
        value = form.get(f"{cat}_price")
        if value in (None, ""):
            raise DomainError(f"Indiquez le prix de vente {label_fr}.")
        sale_prices[cat] = money(value)
        if sale_prices[cat] <= 0:
            raise DomainError(f"Prix de vente {label_fr} invalide.")
    line = PurchaseLine(invoice_id=inv.id, position=len(inv.lines), product_id=product.id, packaging_label=label[:60],
                        pack_count=pack_count, qty_per_pack=per_pack, total_qty=stock_qty, sale_unit=sale_unit,
                        price_per_pack=price, line_total=money(pack_count * price),
                        lot_ref=(form.get("lot_ref") or "").strip()[:40], notes=(form.get("notes") or "")[:255])
    for cat, value in sale_prices.items():
        setattr(line, f"new_{cat}_price", value)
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


def submit_invoice(actor, inv, documents=None):
    """Le gérant (ou sa secrétaire) soumet la facture : le propriétaire doit autoriser la dépense."""
    inv = Session.scalar(lock_row(select(PurchaseInvoice).where(PurchaseInvoice.id == inv.id)))
    if inv.status == "submitted":
        return inv, False
    _editable(actor, inv)
    if not inv.supplier_id:
        raise DomainError("Ajoutez le fournisseur de la facture.")
    if not inv.lines:
        raise DomainError("Ajoutez au moins un produit.")
    _recompute(inv)
    if documents:
        inv.documents = list(inv.documents or []) + documents
        inv.ai_review = {}
    inv.status, inv.submitted_at, inv.submitted_by_id, inv.decision_note = "submitted", utcnow(), actor.id, ""
    audit(actor, "purchase.invoice_submitted", "purchase_invoice", inv.id, after={"total": inv.total})
    if can_approve(actor):  # le propriétaire qui achète lui-même : enregistrée directement, sans auto-demande
        validate_invoice(actor, inv)
        return inv, True
    from .common import notify
    for uid in _owner_ids():
        notify(uid, "approval", f"Achat à autoriser : {inv.number}",
               f"{inv.supplier.name if inv.supplier else ''} — {len(inv.lines)} produit(s), total {inv.total} F. "
               f"Le stock ne sera chargé qu'après votre accord.", link=f"/gestion/achats/{inv.id}", email=True)
    return inv, True


def reject_invoice(actor, inv, reason):
    """Le propriétaire refuse la dépense : la facture revient en brouillon chez le gérant, motif à l'appui."""
    require_approver(actor)
    inv = Session.scalar(lock_row(select(PurchaseInvoice).where(PurchaseInvoice.id == inv.id)))
    if inv.status != "submitted":
        raise DomainError("Cette facture n'attend pas d'autorisation.")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise DomainError("Indiquez le motif du refus.")
    inv.status, inv.decision_note = "draft", reason[:2000]
    audit(actor, "purchase.invoice_rejected", "purchase_invoice", inv.id, reason=reason)
    from .common import notify
    for uid in {inv.created_by_id, inv.submitted_by_id} - {None}:
        notify(uid, "approval", f"Achat refusé : {inv.number}", reason, link=f"/gestion/achats/{inv.id}", email=True)
    return inv


def validate_invoice(actor, inv, documents=None):
    """Autorisation par le propriétaire (verrou + état) : lots, entrées de stock, coût moyen, prix, comptabilité.

    Seule une facture soumise par le gérant peut être autorisée ; rejouée, elle ne charge rien deux fois."""
    require_approver(actor)
    inv = Session.scalar(lock_row(select(PurchaseInvoice).where(PurchaseInvoice.id == inv.id)))
    if inv.status == "validated":
        return inv, False  # rejouée : aucune double entrée de stock (§6.5)
    if inv.status != "submitted":
        raise DomainError("Le gérant doit d'abord soumettre la facture.")
    _recompute(inv)
    for line in inv.lines:
        product = line.product
        if line.sale_unit and line.sale_unit != product.sale_unit and product.is_generic:
            # Produit générique : son unité est fixée par sa première facture.
            product.stock_unit = product.sale_unit = line.sale_unit
            product.sale_factor = Decimal("1")
        lot = Lot(product_id=product.id, purchase_line_id=line.id, lot_ref=line.lot_ref or f"{inv.number}-{line.position + 1}",
                  quantity=line.total_qty, unit_cost=line.unit_cost, supplier_id=inv.supplier_id,
                  direct_price=line.new_direct_price, transformer_price=line.new_transformer_price,
                  reseller_price=line.new_reseller_price)
        Session.add(lot)
        Session.flush()
        inventory.receive_into_cost(product, line.total_qty, line.unit_cost)
        inventory.move(product, line.total_qty, "supplier_in", actor, destination=inv.location, unit_cost=line.unit_cost,
                       reference=("purchase_invoice", inv.id), lot_id=lot.id, idempotency_key=f"pi:{line.id}")
        # Prix propres au lot ; les prix courants restent ceux du plus ancien stock tant qu'il en reste.
        inventory.sync_current_prices(product, actor)
    inv.status, inv.validated_at, inv.validated_by_id = "validated", utcnow(), actor.id
    if documents:
        inv.documents = list(inv.documents or []) + documents
        inv.ai_review = {}  # nouvelles pièces : nouvelle analyse par l'IA
    dims = {"department_id": inv.location.department_id, "supplier_id": inv.supplier_id}
    emit("purchase.invoice.validated", inv.id, number=inv.number, goods_total=inv.goods_total,
         expenses_total=inv.expenses_total, total=inv.total, location_kind="central", dims=dims)
    emit("stock.increased", inv.id, location_id=inv.location_id,
         lines=[{"product_id": l.product_id, "quantity": l.total_qty, "unit_cost": l.unit_cost} for l in inv.lines])
    audit(actor, "purchase.invoice_validated", "purchase_invoice", inv.id, after={"total": inv.total})
    from .common import notify
    for uid in {inv.created_by_id, inv.submitted_by_id} - {None}:
        notify(uid, "approval", f"Achat autorisé : {inv.number}", "Stock chargé ; le fournisseur peut être réglé.",
               link=f"/gestion/achats/{inv.id}", email=True)
    return inv, True


def cancel_invoice(actor, inv, reason):
    if inv.status == "submitted":  # le gérant peut retirer une facture soumise non encore autorisée
        _require_buyer(actor, inv.location.department_id)
    else:
        _editable(actor, inv)
    inv.status = "cancelled"
    audit(actor, "purchase.invoice_cancelled", "purchase_invoice", inv.id, reason=reason)
    notify_owners(actor, f"Facture d'achat annulée : {inv.number}", reason or "", link=f"/gestion/achats/{inv.id}")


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
    notify_owners(actor, f"Fournisseur payé : {inv.number}", f"{amount} F ({SOURCES.get(source, 'avance')})",
                  link=f"/gestion/achats/{inv.id}")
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
                      created_by_id=actor.id, status="requested")
    Session.add(adv)
    Session.flush()
    audit(actor, "advance.requested", "cash_advance", adv.id, after={"amount": amount, "source": source})
    if can_approve(actor):  # avance prise par le propriétaire lui-même : accordée directement
        return decide_advance(actor, adv, True, "Avance du propriétaire")
    from .common import notify
    for uid in _owner_ids():
        notify(uid, "approval", f"Avance à autoriser : {adv.number}", f"{amount} F — {purpose}",
               link="/gestion/avances", email=True)
    return adv


def decide_advance(actor, adv, approve, note=""):
    """Le propriétaire autorise (l'argent sort alors) ou refuse une avance demandée par le gérant."""
    require_approver(actor)
    adv = Session.scalar(lock_row(select(CashAdvance).where(CashAdvance.id == adv.id)))
    if adv.status != "requested":
        raise DomainError("Cette avance n'attend pas d'autorisation.")
    if not approve and len((note or "").strip()) < 3:
        raise DomainError("Indiquez le motif du refus.")
    adv.status = "open" if approve else "rejected"
    adv.approved_by_id, adv.approved_at, adv.decision_note = actor.id, utcnow(), (note or "").strip()[:2000]
    if approve:
        emit("cash.advance.issued", adv.id, amount=adv.amount, source=adv.source, number=adv.number,
             dims={"department_id": adv.department_id} if adv.department_id else {})
    audit(actor, "advance.approved" if approve else "advance.rejected", "cash_advance", adv.id, reason=note)
    from .common import notify
    notify(adv.created_by_id, "approval", f"Avance {adv.number} {'autorisée' if approve else 'refusée'}",
           note or "", link="/gestion/avances", email=True)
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

