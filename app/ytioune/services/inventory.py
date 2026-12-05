"""Service Inventory : emplacements, mouvements, réservations, transferts, inventaires, pertes (§8, §19.6).

Le stock n'est JAMAIS modifié sans mouvement : `move()` est l'unique point d'écriture des soldes.
Valorisation : coût moyen pondéré par référence (STOCK_VALUATION=weighted_average, §16.6).
"""
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..db import Session, lock_row
from ..models import (InventoryCount, InventoryLine, Product, StockBalance, StockLocation, StockMovement,
                      StockReservation, Transfer, TransferLine, ConversionRule)
from ..utils import Conflict, DomainError, NotFound, qty, utcnow
from . import access, organization
from .common import audit, emit, next_number, notify_many

ZERO = Decimal("0")
KINDS = {
    "supplier_in": "Entrée fournisseur", "transfer_out": "Expédition", "transfer_in": "Réception",
    "sale": "Sortie pour vente", "delivery": "Livraison", "return": "Retour", "consumption": "Consommation",
    "loss": "Perte", "breakage": "Casse", "adjustment": "Ajustement d'inventaire",
    "transformation": "Transformation", "conditioning": "Conditionnement", "allocation": "Mise à disposition",
}
LOSS_KINDS = ("loss", "breakage", "expired")
LOCATION_KINDS = {"central": "Dépôt central", "point": "Point", "merchant": "Commerçant", "transit": "Transit"}


def _balance(location_id, product_id, lock=True):
    q = select(StockBalance).where(StockBalance.location_id == location_id, StockBalance.product_id == product_id)
    bal = Session.scalar(lock_row(q) if lock else q)
    if bal is None:
        try:
            with Session.begin_nested():
                bal = StockBalance(location_id=location_id, product_id=product_id, quantity=ZERO, reserved=ZERO)
                Session.add(bal)
                Session.flush()
        except IntegrityError:
            bal = Session.scalar(lock_row(q))
    return bal


def balance(location_id, product_id):
    bal = Session.get(StockBalance, (location_id, product_id))
    return bal.quantity if bal else ZERO


def available(location_id, product_id):
    bal = Session.get(StockBalance, (location_id, product_id))
    return bal.available if bal else ZERO


def move(product, quantity, kind, actor=None, source=None, destination=None, unit_cost=None, reference=("", ""),
         reason="", lot_id=None, idempotency_key=None, use_reserved=ZERO):
    """Enregistre un mouvement et met à jour les soldes sous verrou. Refuse tout stock négatif."""
    quantity = qty(quantity)
    if source is None and destination is None:
        raise DomainError("Un mouvement doit avoir une source ou une destination.")
    if idempotency_key:
        prev = Session.scalar(select(StockMovement).where(StockMovement.idempotency_key == idempotency_key))
        if prev:
            return prev
    cost = Decimal(unit_cost if unit_cost is not None else (product.avg_cost or 0))
    if source is not None:
        src = _balance(source.id, product.id)
        free = src.quantity - src.reserved + use_reserved
        if free < quantity:
            raise DomainError(f"Stock insuffisant pour « {product.name} » ({source.name}) : "
                              f"{free.normalize():f} disponible(s), {quantity.normalize():f} demandé(s).")
        src.quantity -= quantity
        if use_reserved:
            src.reserved = max(ZERO, src.reserved - use_reserved)
    if destination is not None:
        dst = _balance(destination.id, product.id)
        dst.quantity += quantity
    mv = StockMovement(product_id=product.id, quantity=quantity, source_id=getattr(source, "id", None),
                       destination_id=getattr(destination, "id", None), kind=kind, lot_id=lot_id, unit_cost=cost,
                       reference_type=reference[0], reference_id=reference[1] or "", reason=(reason or "")[:255],
                       actor_id=getattr(actor, "id", None), idempotency_key=idempotency_key)
    Session.add(mv)
    Session.flush()
    return mv


def receive_into_cost(product, quantity, unit_cost):
    """Coût moyen pondéré global de la référence, mis à jour à chaque entrée fournisseur."""
    total = Decimal(Session.scalar(select(func.coalesce(func.sum(StockBalance.quantity), 0))
                                   .where(StockBalance.product_id == product.id)) or 0)
    current = Decimal(product.avg_cost or 0)
    new_total = total + quantity
    product.avg_cost = ((total * current + quantity * Decimal(unit_cost)) / new_total).quantize(Decimal("0.0001")) \
        if new_total > 0 else Decimal(unit_cost)


# ------------------------------------------------------------------ réservations (commandes)
def reserve(order_id, product, location, quantity):
    bal = _balance(location.id, product.id)
    if bal.available < quantity:
        raise DomainError(f"Stock général insuffisant pour « {product.name} » : "
                          f"{bal.available.normalize():f} disponible(s).")
    bal.reserved += quantity
    res = StockReservation(order_id=order_id, product_id=product.id, location_id=location.id, quantity=quantity)
    Session.add(res)
    return res


def release_reservations(order_id):
    for res in Session.scalars(select(StockReservation).where(StockReservation.order_id == order_id,
                                                              StockReservation.status == "active")):
        bal = _balance(res.location_id, res.product_id)
        bal.reserved = max(ZERO, bal.reserved - res.quantity)
        res.status = "released"


# ------------------------------------------------------------------ transferts (avec transit)
def _value(lines):
    return sum((Decimal(l.quantity) * Decimal(l.unit_cost) for l in lines), ZERO).quantize(Decimal("0.01"))


def ship(actor, source, destination, items, note="", order_id=None, allocation_id=None, reserved_order=False):
    """Expédition : source → transit. La réception confirmée fait passer transit → destination (§8.1)."""
    if source.id == destination.id:
        raise DomainError("La source et la destination doivent différer.")
    dep_id = source.department_id or destination.department_id
    transit = organization.transit_location(dep_id)
    if transit is None:
        raise DomainError("Aucun emplacement de transit pour ce département.")
    tr = Transfer(number=next_number("TRF"), source_id=source.id, destination_id=destination.id, order_id=order_id,
                  allocation_id=allocation_id, note=(note or "")[:255], created_by_id=actor.id)
    Session.add(tr)
    Session.flush()
    for product, quantity in items:
        quantity = qty(quantity)
        line = TransferLine(transfer_id=tr.id, product_id=product.id, quantity=quantity, unit_cost=product.avg_cost or 0)
        Session.add(line)
        move(product, quantity, "transfer_out", actor, source=source, destination=transit,
             reference=("transfer", tr.id), use_reserved=quantity if reserved_order else ZERO)
    Session.flush()
    Session.refresh(tr)
    emit("stock.transferred", tr.id, phase="shipped", value=_value(tr.lines), from_kind=organization.accounting_kind(source), to_kind="transit",
         dims=organization.dims_for_location(source), number=tr.number)
    audit(actor, "stock.transfer_shipped", "transfer", tr.id, after={"from": source.id, "to": destination.id})
    return tr


def receive(actor, transfer, received=None, note=""):
    """Réception (éventuellement partielle) : les écarts deviennent des pertes de transit tracées."""
    if transfer.status != "in_transit":
        raise DomainError("Ce transfert a déjà été réceptionné ou annulé.")
    dest = transfer.destination
    _require_location_access(actor, dest)
    transit = organization.transit_location(transfer.source.department_id or dest.department_id)
    received = received or {}
    lost_value, in_value = ZERO, ZERO
    for line in transfer.lines:
        got = qty(received.get(line.id, line.quantity), "Quantité reçue", allow_zero=True)
        if got > line.quantity:
            raise DomainError("La quantité reçue ne peut pas dépasser la quantité expédiée.")
        line.received_quantity = got
        if got > 0:
            move(line.product, got, "transfer_in", actor, source=transit, destination=dest,
                 unit_cost=line.unit_cost, reference=("transfer", transfer.id))
            in_value += got * Decimal(line.unit_cost)
        missing = line.quantity - got
        if missing > 0:
            move(line.product, missing, "loss", actor, source=transit, unit_cost=line.unit_cost,
                 reference=("transfer", transfer.id), reason=f"Écart de réception {transfer.number} {note}".strip())
            lost_value += missing * Decimal(line.unit_cost)
    transfer.status, transfer.received_at, transfer.received_by_id = "received", utcnow(), actor.id
    emit("stock.transferred", transfer.id, phase="received", value=in_value.quantize(Decimal("0.01")),
         from_kind="transit", to_kind=organization.accounting_kind(dest), dims=organization.dims_for_location(dest), number=transfer.number)
    if lost_value > 0:
        emit("stock.adjusted", transfer.id, kind="loss", location_kind="transit",
             value=(-lost_value).quantize(Decimal("0.01")), dims=organization.dims_for_location(dest),
             reason=f"Écart de réception {transfer.number}")
    audit(actor, "stock.transfer_received", "transfer", transfer.id, after={"lost_value": lost_value})
    return transfer


# ------------------------------------------------------------------ pertes, ajustements, conditionnement
def _require_location_access(actor, location):
    if location.kind == "point":
        access.require_point(actor, location.point_id)
    elif location.kind == "merchant":
        from ..models import Merchant
        m = Session.get(Merchant, location.merchant_id)
        access.require(m and (m.user_id == actor.id or access.scope_covers(actor, "quartier", m.quartier_id,
                                                                           access.MANAGERS)),
                       "Emplacement hors de votre périmètre.")
    else:
        access.require(access.is_global(actor) or (location.department_id and access.scope_covers(
            actor, "department", location.department_id, ("department_manager",))),
            "Seuls la direction et le gérant du département gèrent ce dépôt.")


def declare_loss(actor, location, product, quantity, kind, reason, idempotency_key=None):
    if idempotency_key:
        prev = Session.scalar(select(StockMovement).where(StockMovement.idempotency_key == idempotency_key))
        if prev:
            return prev
    if kind not in LOSS_KINDS:
        raise DomainError("Type de perte invalide.")
    if not (reason or "").strip():
        raise DomainError("Le motif est obligatoire.")
    _require_location_access(actor, location)
    mv = move(product, quantity, "breakage" if kind == "breakage" else "loss", actor, source=location,
              reason=f"{kind}: {reason}", idempotency_key=idempotency_key)
    value = (Decimal(mv.quantity) * Decimal(mv.unit_cost)).quantize(Decimal("0.01"))
    emit("stock.adjusted", mv.id, kind="loss", location_kind=organization.accounting_kind(location), value=-value,
         dims={**organization.dims_for_location(location), "product_id": product.id}, reason=reason)
    audit(actor, "stock.loss", "product", product.id, after={"quantity": quantity, "location": location.id}, reason=reason)
    return mv


def condition(actor, location, rule, runs, reason=""):
    """Conditionnement / transformation : consomme la source, crée la référence cible (§4.2)."""
    _require_location_access(actor, location)
    runs = qty(runs, "Nombre d'opérations")
    src, dst = rule.from_product, rule.to_product
    consumed, produced = rule.from_quantity * runs, rule.to_quantity * runs
    out = move(src, consumed, "conditioning", actor, source=location, reference=("conversion", rule.id), reason=reason)
    value = Decimal(out.quantity) * Decimal(out.unit_cost)
    unit_cost = (value / produced).quantize(Decimal("0.0001"))
    receive_into_cost(dst, produced, unit_cost)
    move(dst, produced, "conditioning", actor, destination=location, unit_cost=unit_cost,
         reference=("conversion", rule.id), reason=reason)
    emit("stock.conditioned", rule.id, location_kind=organization.accounting_kind(location), value=value.quantize(Decimal("0.01")),
         dims=organization.dims_for_location(location))
    audit(actor, "stock.conditioned", "conversion", rule.id, after={"runs": runs, "location": location.id})
    return consumed, produced


# ------------------------------------------------------------------ inventaires physiques (§8.4, §13.7)
def open_count(actor, location, product_ids=None, participants="", note=""):
    _require_location_access(actor, location)
    if Session.scalar(select(InventoryCount.id).where(InventoryCount.location_id == location.id,
                                                      InventoryCount.status == "open")):
        raise Conflict("Un inventaire est déjà en cours sur cet emplacement.")
    count = InventoryCount(number=next_number("INV"), location_id=location.id, responsible_id=actor.id,
                           participants=(participants or "")[:255], note=note or "")
    Session.add(count)
    Session.flush()
    q = select(StockBalance).where(StockBalance.location_id == location.id)
    if product_ids:
        q = q.where(StockBalance.product_id.in_(product_ids))
    for bal in Session.scalars(q):
        Session.add(InventoryLine(count_id=count.id, product_id=bal.product_id, theoretical=bal.quantity,
                                  unit_cost=bal.product.avg_cost or 0))
    audit(actor, "inventory.opened", "inventory", count.id, after={"location": location.id})
    return count


def record_counts(actor, count, values, reasons=None):
    if count.status != "open":
        raise DomainError("Inventaire clôturé.")
    _require_location_access(actor, count.location)
    reasons = reasons or {}
    for line in count.lines:
        if values.get(line.id) not in (None, ""):
            line.counted = qty(values[line.id], "Quantité comptée", allow_zero=True)
            line.reason = (reasons.get(line.id) or "")[:255]


def validate_count(actor, count):
    """Valide l'inventaire : chaque écart devient un mouvement de régularisation (jamais une réécriture)."""
    if count.status != "open":
        raise DomainError("Inventaire déjà clôturé.")
    loc = count.location
    _require_location_access(actor, loc)
    if loc.kind in ("point", "merchant"):
        access.require(access.has_role(actor, *access.MANAGERS), "La validation revient à un responsable habilité.")
    if any(line.counted is None for line in count.lines):
        raise DomainError("Toutes les lignes doivent être comptées avant validation.")
    total_value = ZERO
    for line in count.lines:
        current = balance(loc.id, line.product_id)  # les mouvements survenus pendant le comptage sont pris en compte
        diff = line.counted - current
        if diff == 0:
            continue
        if diff > 0 and not line.reason:
            raise DomainError(f"Justifiez l'excédent constaté sur « {line.product.name} ».")
        if diff < 0 and not line.reason:
            raise DomainError(f"Justifiez le manquant constaté sur « {line.product.name} ».")
        if diff > 0:
            move(line.product, diff, "adjustment", actor, destination=loc, unit_cost=line.unit_cost,
                 reference=("inventory", count.id), reason=line.reason)
        else:
            move(line.product, -diff, "adjustment", actor, source=loc, unit_cost=line.unit_cost,
                 reference=("inventory", count.id), reason=line.reason)
        total_value += diff * Decimal(line.unit_cost)
    count.status, count.validated_at, count.validated_by_id = "validated", utcnow(), actor.id
    if total_value != 0:
        emit("stock.adjusted", count.id, kind="inventory", location_kind=organization.accounting_kind(loc),
             value=total_value.quantize(Decimal("0.01")), dims=organization.dims_for_location(loc),
             reason=f"Inventaire {count.number}")
    emit("merchant.inventory.completed" if loc.kind == "merchant" else "stock.inventory.completed", count.id,
         location_id=loc.id, value=total_value.quantize(Decimal("0.01")))
    audit(actor, "inventory.validated", "inventory", count.id, after={"value_diff": total_value})
    return total_value


# ------------------------------------------------------------------ consultation
def locations_for(user):
    q = select(StockLocation).where(StockLocation.active.is_(True)).order_by(StockLocation.kind, StockLocation.name)
    locs = Session.scalars(q).all()
    if access.is_global(user, "owner", "accountant"):
        return locs
    points = access.point_ids_in_scope(user) or set()
    deps = access.department_ids_in_scope(user, ("department_manager",)) or set()
    quartiers = access.quartier_ids_in_scope(user, access.MANAGERS) or set()
    result = []
    for loc in locs:
        if loc.kind == "point" and loc.point_id in points:
            result.append(loc)
        elif loc.kind in ("central", "transit") and loc.department_id in deps:
            result.append(loc)
        elif loc.kind == "merchant":
            from ..models import Merchant
            m = Session.get(Merchant, loc.merchant_id)
            if m and (m.quartier_id in quartiers or m.user_id == user.id):
                result.append(loc)
    return result


def get_location(location_id, user):
    loc = Session.get(StockLocation, location_id)
    if not loc:
        raise NotFound("Emplacement introuvable.")
    access.require(loc in locations_for(user), "Emplacement hors de votre périmètre.")
    return loc


def balances(location_id, only_positive=False):
    q = (select(StockBalance).join(Product, StockBalance.product_id == Product.id)
         .where(StockBalance.location_id == location_id).order_by(Product.name))
    if only_positive:
        q = q.where(StockBalance.quantity > 0)
    return Session.scalars(q).all()


def movements(location_id=None, product_id=None, limit=200):
    q = select(StockMovement).order_by(StockMovement.created_at.desc()).limit(limit)
    if location_id:
        q = q.where((StockMovement.source_id == location_id) | (StockMovement.destination_id == location_id))
    if product_id:
        q = q.where(StockMovement.product_id == product_id)
    return Session.scalars(q).all()


def rebuild_check(location_id=None):
    """Reconstruit les quantités à partir des mouvements et compare aux soldes (§8.3)."""
    problems = []
    q = select(StockBalance)
    if location_id:
        q = q.where(StockBalance.location_id == location_id)
    for bal in Session.scalars(q):
        inflow = Session.scalar(select(func.coalesce(func.sum(StockMovement.quantity), 0)).where(
            StockMovement.destination_id == bal.location_id, StockMovement.product_id == bal.product_id)) or 0
        outflow = Session.scalar(select(func.coalesce(func.sum(StockMovement.quantity), 0)).where(
            StockMovement.source_id == bal.location_id, StockMovement.product_id == bal.product_id)) or 0
        if Decimal(inflow) - Decimal(outflow) != Decimal(bal.quantity):
            problems.append({"location": bal.location_id, "product": bal.product_id,
                             "balance": str(bal.quantity), "movements": str(Decimal(inflow) - Decimal(outflow))})
    return problems


def valuation(user=None):
    """Valeur du stock au coût moyen, par type d'emplacement (vue opérationnelle)."""
    rows = Session.execute(select(StockLocation.kind, func.sum(StockBalance.quantity * Product.avg_cost))
                           .join(StockLocation, StockBalance.location_id == StockLocation.id)
                           .join(Product, StockBalance.product_id == Product.id)
                           .group_by(StockLocation.kind)).all()
    return {kind: Decimal(value or 0).quantize(Decimal("0.01")) for kind, value in rows}


def low_stock_alert(location, threshold=Decimal("0")):
    rows = [b for b in balances(location.id) if b.quantity <= threshold]
    if rows and location.point_id:
        managers = [u.id for u in organization.point_managers(location.point_id)]
        notify_many(managers, "stock", "Stock épuisé au point", ", ".join(b.product.name for b in rows[:5]),
                    link="/gestion/stocks")
    return rows


def conversion_rules():
    return Session.scalars(select(ConversionRule)).all()
