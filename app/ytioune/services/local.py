"""Gestion des ressources en local (readme_cons §5.1, §7–§9).

Un point ou un commerçant peut travailler hors connexion depuis l'application desktop/mobile
(SQLite local). L'appareil est enregistré et reçoit un jeton propre (révocable, stocké haché).
Il télécharge un instantané (catalogue, tarifs, stock de son emplacement), enregistre ses
opérations localement puis les synchronise par lots. Chaque opération porte une clé unique :
un lot rejoué n'est jamais appliqué deux fois. Le serveur reste seul à comptabiliser :
chaque opération repasse par les mêmes services et contrôles (stock, prix, droits).
"""
from sqlalchemy import select

from ..db import Session
from ..models import LocalDevice, Merchant, StockLocation, SyncBatch, User
from ..utils import DomainError, Forbidden, NotFound, sha256, token, utcnow
from . import access, catalog, inventory

MAX_OPS = 200


def register_device(actor, name, location_id):
    loc = Session.get(StockLocation, location_id or "")
    if not loc or loc.kind not in ("point", "merchant"):
        raise NotFound("Emplacement invalide (point ou commerçant).")
    if loc.kind == "point":
        access.require_point(actor, loc.point_id, ("owner", "quartier_manager", "point_manager"))
    else:
        m = Session.get(Merchant, loc.merchant_id)
        access.require(m and m.user_id == actor.id, "Seul le commerçant enregistre ses appareils.")
    name = (name or "").strip()[:80]
    if len(name) < 2:
        raise DomainError("Nommez l'appareil.")
    raw = "ytd_" + token(32)
    dev = LocalDevice(user_id=actor.id, name=name, location_id=loc.id, token_hash=sha256(raw))
    Session.add(dev)
    Session.flush()
    return dev, raw  # le jeton n'est affiché qu'une seule fois


def revoke_device(actor, device_id):
    dev = Session.get(LocalDevice, device_id or "")
    if not dev:
        raise NotFound("Appareil introuvable.")
    loc = dev.location
    allowed = dev.user_id == actor.id or (loc.kind == "point" and access.can_manage_point(actor, loc.point_id, access.MANAGERS))
    access.require(allowed, "Accès refusé.")
    dev.status = "revoked"
    return dev


def devices(user):
    return Session.scalars(select(LocalDevice).where(LocalDevice.user_id == user.id)
                           .order_by(LocalDevice.created_at.desc())).all()


def authenticate(raw):
    dev = Session.scalar(select(LocalDevice).where(LocalDevice.token_hash == sha256(raw or "")))
    if not dev or dev.status != "active":
        raise Forbidden("Appareil non autorisé.")
    user = Session.get(User, dev.user_id)
    if not user or user.state != "active":
        raise Forbidden("Compte non opérationnel.")
    # Les droits sont réévalués à chaque appel : un rôle retiré coupe la synchronisation.
    loc = dev.location
    if loc.kind == "point" and not access.can_manage_point(user, loc.point_id, ("owner", "quartier_manager",
                                                                                 "point_manager")):
        raise Forbidden("Ce compte ne gère plus ce point.")
    return dev, user


def snapshot(dev, user):
    """Données nécessaires au travail hors ligne : produits, prix applicables, stock de l'emplacement."""
    loc = dev.location
    stock = {b.product_id: str(b.quantity) for b in inventory.balances(loc.id)}
    merchant = Session.get(Merchant, loc.merchant_id) if loc.merchant_id else None
    products = []
    for p in catalog.search(only_available=False, limit=5000):
        products.append({"id": p.id, "sku": p.sku, "name": p.name, "barcode": p.barcode, "qr": p.qr_token,
                         "stock_unit": p.stock_unit, "sale_unit": p.sale_unit, "sale_factor": str(p.sale_factor),
                         "prices": {"direct": str(p.direct_price), "transformer": str(p.transformer_price),
                                    "reseller": str(p.reseller_price)},
                         "stock": stock.get(p.id, "0")})
    return {"generated_at": utcnow().isoformat(timespec="seconds"), "location": {"id": loc.id, "kind": loc.kind,
            "name": loc.name}, "merchant": merchant.id if merchant else None, "user": user.display_name,
            "products": products}


def sync(dev, user, batch_key, operations):
    """Applique un lot d'opérations locales. Chaque opération est isolée (point de sauvegarde)."""
    if not batch_key or len(batch_key) > 60:
        raise DomainError("Clé de lot invalide.")
    key = f"{dev.id}:{batch_key}"
    prev = Session.scalar(select(SyncBatch).where(SyncBatch.batch_key == key))
    if prev:
        return prev
    if not isinstance(operations, list) or len(operations) > MAX_OPS:
        raise DomainError(f"Un lot contient au plus {MAX_OPS} opérations.")
    applied, rejected = 0, []
    for i, op in enumerate(operations):
        op_key = str((op or {}).get("key") or "")[:40]
        if not op_key:
            rejected.append({"index": i, "error": "Clé d'opération manquante."})
            continue
        try:
            with Session.begin_nested():
                _apply(dev, user, op, f"local:{dev.id}:{op_key}")
            applied += 1
        except DomainError as exc:
            rejected.append({"index": i, "key": op_key, "error": str(exc)})
    batch = SyncBatch(device_id=dev.id, batch_key=key, received=len(operations), applied=applied, rejected=rejected)
    Session.add(batch)
    dev.last_sync_at = utcnow()
    return batch


def _apply(dev, user, op, idem):
    from . import merchants, payments, sales
    loc = dev.location
    kind = op.get("op")
    items = op.get("items") or []
    if kind == "sale" and loc.kind == "point":
        sale, created = sales.point_sale(user, loc.point_id, [(i.get("product"), i.get("quantity")) for i in items],
                                         customer_name=op.get("customer_name", ""),
                                         customer_phone=op.get("customer_phone", ""), idempotency_key=idem)
        pay = op.get("payment") or {}
        if created and pay.get("method"):
            payments.pay_sale(user, sale, pay["method"], pay.get("amount"), pay.get("transaction_ref", ""))
    elif kind == "loss":
        product = catalog.get(op.get("product"))
        inventory.declare_loss(user, loc, product, op.get("quantity"), op.get("loss_kind", "loss"),
                               op.get("reason", ""), idempotency_key=idem)
    elif kind == "declaration" and loc.kind == "merchant":
        m = Session.get(Merchant, loc.merchant_id)
        merchants.declare(user, m, op.get("declaration"), op.get("product"), op.get("quantity"),
                          op.get("unit_price"), op.get("note", ""), idempotency_key=idem)
    else:
        raise DomainError("Opération non prise en charge pour cet emplacement.")
