"""Chaîne verticale du stock : département → communes → quartiers → points (à la commande).

- Seule entrée des produits : la facture d'achat du gérant, autorisée par le propriétaire (dépôt du département).
- Chaque niveau dédie une partie de son stock au niveau inférieur : le gérant à ses communes, le responsable de
  commune à ses quartiers. Le quartier ravitaille ses points à chaque commande client (orders.review/dispatch).
- Le niveau inférieur peut aussi demander un réassort ; le niveau supérieur l'honore (quantités ajustables) ou
  le refuse. Dans tous les cas, celui qui reçoit confirme la réception (écarts = pertes de transit tracées).
- Chaque envoi garde sa trace : composition, date, moyen d'acheminement, transporteur, expéditeur,
  destinataire, réception (date, personne, écarts). Le propriétaire voit tout et est avisé de chaque envoi.
"""
from decimal import Decimal

from sqlalchemy import or_, select

from ..db import Session, lock_row
from ..models import StockLocation, StockRequest, Transfer
from ..utils import DomainError, NotFound, qty, utcnow
from . import access, catalog, inventory, organization
from .common import audit, next_number, notify_many, notify_owners

LEVELS = {"central": "Département", "commune": "Commune", "quartier": "Quartier"}
TRANSPORTS = {"vehicule": "Véhicule de l'entreprise", "transporteur": "Transporteur", "moto": "Moto / tricycle",
              "charrette": "Charrette", "a_pied": "À pied / porté", "autre": "Autre"}


def managers_of(location):
    """Responsables à prévenir pour un emplacement de la chaîne."""
    from ..models import RoleAssignment, User
    role, scope = {"central": ("department_manager", location.department_id),
                   "commune": ("commune_manager", location.commune_id),
                   "quartier": ("quartier_manager", location.quartier_id)}.get(location.kind, (None, None))
    if not role:
        return []
    return Session.scalars(select(User.id).join(RoleAssignment, RoleAssignment.user_id == User.id).where(
        RoleAssignment.role == role, RoleAssignment.scope_id == scope, RoleAssignment.status == "active")).all()


def managed_levels(user):
    """Emplacements de la chaîne que l'utilisateur opère (expédier, demander, réceptionner)."""
    out = []
    for loc in inventory.locations_for(user):
        if loc.kind in LEVELS:
            try:
                inventory._require_location_access(user, loc)
            except Exception:
                continue
            out.append(loc)
    return out


def visible_levels(user):
    return [loc for loc in inventory.locations_for(user) if loc.kind in LEVELS]


def _items(raw):
    items = []
    for product_id, quantity in raw:
        if not product_id or quantity in (None, "", "0"):
            continue
        items.append((catalog.get(product_id), qty(quantity)))
    if not items:
        raise DomainError("Ajoutez au moins un produit et sa quantité.")
    return items


def send(actor, source, destination, items, note="", transport="", carrier="", request=None):
    """Dédie une partie du stock au niveau inférieur (expédition tracée, réception à confirmer)."""
    inventory._require_location_access(actor, source)
    access.require(destination in organization.child_locations(source),
                   "Envoi possible uniquement vers les niveaux que vous ravitaillez "
                   "(département → ses communes, commune → ses quartiers).")
    if transport and transport not in TRANSPORTS:
        raise DomainError("Moyen d'acheminement invalide.")
    items = _items(items)
    for product, quantity in items:
        if inventory.available(source.id, product.id) < quantity:
            raise DomainError(f"Stock insuffisant pour « {product.name} » ({inventory.available(source.id, product.id)}"
                              f" disponible).")
    tr = inventory.ship(actor, source, destination, items, note=note)
    tr.transport, tr.carrier = transport or "", (carrier or "").strip()[:120]
    tr.request_id = request.id if request else None
    Session.flush()
    lines = ", ".join(f"{p.name} {q} {p.stock_unit}" for p, q in items)
    notify_many(managers_of(destination), "stock", f"Envoi {tr.number} en route",
                f"De {source.name} : {lines}. Confirmez la réception à l'arrivée.", link="/gestion/repartition")
    notify_owners(actor, f"Stock dédié : {source.name} → {destination.name}", lines, link="/gestion/repartition")
    return tr


def receive(actor, transfer, received=None, note=""):
    tr = inventory.receive(actor, transfer, received, note)
    short = [l for l in tr.lines if (l.received_quantity or 0) < l.quantity]
    notify_many(managers_of(tr.source), "stock", f"Envoi {tr.number} réceptionné",
                f"{tr.destination.name}" + (" — avec écart" if short else ""), link="/gestion/repartition")
    return tr


def request_restock(actor, location, items, note=""):
    """Demande de réassort au niveau supérieur (commune → département, quartier → commune)."""
    inventory._require_location_access(actor, location)
    supplier = organization.parent_location(location)
    if supplier is None:
        raise DomainError("Ce stock n'a pas de niveau supérieur à qui demander.")
    items = _items(items)
    req = StockRequest(number=next_number("DRS"), requester_location_id=location.id,
                       supplier_location_id=supplier.id, note=(note or "").strip()[:2000], requested_by_id=actor.id,
                       items=[{"product_id": p.id, "quantity": str(q)} for p, q in items])
    Session.add(req)
    Session.flush()
    audit(actor, "stock.request_created", "stock_request", req.id, after={"items": req.items})
    notify_many(managers_of(supplier), "stock", f"Demande de réassort {req.number}",
                f"{location.name} : " + ", ".join(f"{p.name} {q}" for p, q in items), link="/gestion/repartition")
    return req


def _lock_request(req):
    req = Session.scalar(lock_row(select(StockRequest).where(StockRequest.id == req.id)))
    if req is None:
        raise NotFound("Demande introuvable.")
    if req.status != "pending":
        raise DomainError("Cette demande a déjà été traitée.")
    return req


def fulfill(actor, req, quantities, note="", transport="", carrier=""):
    """Le niveau supérieur honore la demande (quantités ajustables) : l'envoi part, tracé et lié à la demande."""
    req = _lock_request(req)
    items = [(i["product_id"], quantities.get(i["product_id"], i["quantity"])) for i in req.items]
    tr = send(actor, req.supplier, req.requester, items, note=note or f"Demande {req.number}",
              transport=transport, carrier=carrier, request=req)
    req.status, req.decided_by_id, req.decided_at = "fulfilled", actor.id, utcnow()
    req.decision_note = (note or "")[:2000]
    audit(actor, "stock.request_fulfilled", "stock_request", req.id, after={"transfer": tr.number})
    return tr


def reject(actor, req, note):
    req = _lock_request(req)
    inventory._require_location_access(actor, req.supplier)
    if len((note or "").strip()) < 3:
        raise DomainError("Indiquez le motif du refus.")
    req.status, req.decided_by_id, req.decided_at, req.decision_note = "rejected", actor.id, utcnow(), note.strip()
    audit(actor, "stock.request_rejected", "stock_request", req.id, reason=note)
    notify_many(managers_of(req.requester), "stock", f"Demande {req.number} refusée", note, link="/gestion/repartition")
    return req


def incoming_transfers(locations):
    ids = [l.id for l in locations]
    if not ids:
        return []
    return Session.scalars(select(Transfer).where(Transfer.destination_id.in_(ids), Transfer.status == "in_transit")
                           .order_by(Transfer.created_at)).all()


def pending_requests(locations, as_supplier=True):
    ids = [l.id for l in locations]
    if not ids:
        return []
    col = StockRequest.supplier_location_id if as_supplier else StockRequest.requester_location_id
    q = select(StockRequest).where(col.in_(ids))
    if as_supplier:
        q = q.where(StockRequest.status == "pending")
    return Session.scalars(q.order_by(StockRequest.created_at.desc()).limit(100)).all()


def trace(locations, limit=200):
    """Historique des envois partis de ces stocks ou reçus par eux : quoi, quand, comment, à qui, reçu par qui."""
    ids = [l.id for l in locations]
    if not ids:
        return []
    return Session.scalars(select(Transfer).where(or_(Transfer.source_id.in_(ids), Transfer.destination_id.in_(ids)))
                           .where(Transfer.order_id.is_(None), Transfer.allocation_id.is_(None))
                           .order_by(Transfer.created_at.desc()).limit(limit)).all()


def stock_of(location):
    """Stock disponible d'un niveau : [(produit, quantité, réservé)]."""
    return [(b.product, b.quantity, b.reserved) for b in inventory.balances(location.id, True)]


def dedicated_total(location):
    """Total déjà dédié aux niveaux inférieurs (somme des envois), par produit."""
    totals = {}
    for tr in Session.scalars(select(Transfer).where(Transfer.source_id == location.id,
                                                    Transfer.status != "cancelled")):
        for l in tr.lines:
            totals[l.product_id] = totals.get(l.product_id, Decimal("0")) + l.quantity
    return totals


def get_request(request_id):
    req = Session.get(StockRequest, request_id or "")
    if req is None:
        raise NotFound("Demande introuvable.")
    return req


def get_transfer(transfer_id):
    tr = Session.get(Transfer, transfer_id or "")
    if tr is None:
        raise NotFound("Envoi introuvable.")
    return tr


def location_label(location):
    return f"{LEVELS.get(location.kind, location.kind)} — {location.name.split('— ')[-1]}"


def get_level(location_id, user):
    loc = Session.get(StockLocation, location_id or "")
    if loc is None or loc.kind not in LEVELS:
        raise NotFound("Stock introuvable.")
    access.require(loc in inventory.locations_for(user), "Stock hors de votre périmètre.")
    return loc
