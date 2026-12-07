"""Service Product Catalog : familles, références (formats), unités, conditionnements, prix (§4, §5, §7)."""
import io
from decimal import Decimal
import secrets

from flask import current_app
from sqlalchemy import func, or_, select

from ..db import Session
from ..models import ConversionRule, Packaging, PriceHistory, Product, ProductFamily, StockBalance, Unit
from ..utils import Conflict, DomainError, NotFound, money, qty
from . import access, storage
from .common import audit, emit, notify_owners

DEFAULT_UNITS = [
    ("kg", "kilogramme", "mass"), ("g", "gramme", "mass"), ("t", "tonne", "mass"),
    ("l", "litre", "volume"), ("ml", "millilitre", "volume"),
    ("piece", "pièce", "count"), ("sachet", "sachet", "count"), ("bouteille", "bouteille", "count"),
    ("bidon", "bidon", "count"), ("sac", "sac", "count"), ("carton", "carton", "count"), ("paquet", "paquet", "count"),
    ("pot", "pot", "count"),
]
PRICE_FIELDS = {"direct": "direct_price", "transformer": "transformer_price", "reseller": "reseller_price"}
CATALOG_ROLES = ("owner", "department_manager")  # créer : le propriétaire, le gérant et leurs secrétaires


def ensure_units():
    for code, label, dim in DEFAULT_UNITS:
        if not Session.get(Unit, code):
            Session.add(Unit(code=code, label=label, dimension=dim))
    Session.flush()


def units():
    return Session.scalars(select(Unit).order_by(Unit.dimension, Unit.code)).all()


def can_edit(user):
    return access.has_role(user, *CATALOG_ROLES)


PRICE_LABELS = {"direct": "Particulier", "transformer": "Pro direct", "reseller": "Pro revendeur"}
MODIFY_ROLES = ("owner", "department_manager")  # + leurs secrétaires (rôle délégué)


def can_modify(user):
    """Modifier une fiche produit (nom, unité, photo, prix…) : le propriétaire et le gérant de département (et leurs
    secrétaires). Le propriétaire est avisé des modifications faites par les autres."""
    return not getattr(user, "is_system", False) and access.has_role(user, *MODIFY_ROLES)


def _require_modifier(user):
    access.require(can_modify(user), "Seuls le propriétaire, le gérant de département et leurs secrétaires modifient les produits.")


def _require_editor(user):
    access.require(can_edit(user), "Seuls le propriétaire, le gérant de département et leurs secrétaires créent les produits.")


def create_family(actor, name, category=""):
    _require_editor(actor)
    name = (name or "").strip()[:120]
    if len(name) < 2:
        raise DomainError("Nom de famille invalide.")
    if Session.scalar(select(ProductFamily.id).where(func.lower(ProductFamily.name) == name.lower())):
        raise Conflict("Cette famille existe déjà.")
    fam = ProductFamily(name=name, category=(category or "").strip()[:80])
    Session.add(fam)
    Session.flush()
    audit(actor, "family.created", "family", fam.id, after={"name": name})
    return fam


def _unit(code):
    unit = Session.get(Unit, code or "")
    if not unit:
        raise DomainError("Unité inconnue.")
    return unit


def _sku(name):
    base = "".join(c for c in name.upper() if c.isalnum())[:6] or "REF"
    while True:
        sku = f"{base}-{secrets.randbelow(10**5):05d}"
        if not Session.scalar(select(Product.id).where(Product.sku == sku)):
            return sku


def create_product(actor, form, image=None):
    _require_editor(actor)
    name = (form.get("name") or "").strip()[:160]
    if len(name) < 2:
        raise DomainError("Nom commercial invalide.")
    # L'unité de stock n'est plus saisie à la création : elle suit l'unité de vente
    # (la gestion de stock détaillée se fait à la facturation/réception).
    sale_unit = _unit(form.get("sale_unit") or form.get("stock_unit") or "piece")
    stock_unit = _unit(form.get("stock_unit") or sale_unit.code)
    factor = qty(form.get("sale_factor") or 1, "Facteur de vente")
    if sale_unit.code == stock_unit.code and factor != 1:
        factor = Decimal("1")
    barcode = (form.get("barcode") or "").strip() or None
    if barcode and Session.scalar(select(Product.id).where(Product.barcode == barcode)):
        raise Conflict("Ce code-barres est déjà attribué.")
    family_id = form.get("family_id") or None
    if family_id and not Session.get(ProductFamily, family_id):
        raise NotFound("Famille introuvable.")
    product = Product(name=name, family_id=family_id, sku=_sku(name), qr_token=secrets.token_hex(8), barcode=barcode,
                      description=(form.get("description") or "").strip()[:2000], stock_unit=stock_unit.code,
                      sale_unit=sale_unit.code, sale_factor=factor,
                      direct_price=money(form.get("direct_price")), transformer_price=money(form.get("transformer_price")),
                      reseller_price=money(form.get("reseller_price")), available=form.get("available", "1") == "1")
    for field in ("direct_price", "transformer_price", "reseller_price"):
        if getattr(product, field) < 0:
            raise DomainError("Les prix doivent être positifs.")
    Session.add(product)
    Session.flush()
    if image and getattr(image, "filename", ""):
        product.image = storage.save_upload(image, f"products/{product.id}") or ""
    for cat, field in PRICE_FIELDS.items():
        Session.add(PriceHistory(product_id=product.id, category=cat, old_price=0, new_price=getattr(product, field),
                                 actor_id=actor.id, reason="Création"))
    audit(actor, "product.created", "product", product.id, after={"name": name, "sku": product.sku})
    notify_owners(actor, f"Nouveau produit : {name}", "", link=f"/gestion/catalogue/{product.id}")
    emit("product.created", product.id, name=name, sku=product.sku, family_id=family_id)
    return product


def create_generic(actor, form, image=None):
    """Produit générique : un nom et une unité (ex. « Oignon », kg ; « Huile en bouteille », bouteille). Il devient
    un produit réel à sa première entrée de stock (facture d'achat validée) ; les prix se fixent à la facturation
    ou ensuite dans le catalogue."""
    unit = (form.get("unit") or "").strip()
    if not unit:
        raise DomainError("Choisissez l'unité du produit.")
    name = (form.get("name") or "").strip()
    if Session.scalar(select(Product.id).where(func.lower(Product.name) == name.lower(), Product.archived.is_(False))):
        raise Conflict("Un produit porte déjà ce nom.")
    return create_product(actor, {"name": name, "stock_unit": unit, "sale_unit": unit, "family_id": form.get("family_id"),
                                  "description": form.get("description") or "", "available": "1"}, image)


def update_product(actor, product, form, image=None):
    _require_modifier(actor)
    before_ai = (product.name, product.description, product.image)
    before = {"name": product.name, "available": product.available, "barcode": product.barcode}
    product.name = (form.get("name") or product.name).strip()[:160]
    product.description = (form.get("description") or "").strip()[:2000]
    barcode = (form.get("barcode") or "").strip() or None
    if barcode != product.barcode and barcode and Session.scalar(select(Product.id).where(Product.barcode == barcode)):
        raise Conflict("Ce code-barres est déjà attribué.")
    product.barcode = barcode
    product.family_id = form.get("family_id") or None
    product.available = form.get("available") == "1"
    if len(product.name) < 2:
        raise DomainError("Nom invalide.")
    if Session.scalar(select(Product.id).where(func.lower(Product.name) == product.name.lower(), Product.id != product.id,
                                               Product.archived.is_(False))):
        raise Conflict("Un autre produit porte déjà ce nom.")
    unit = (form.get("unit") or "").strip()
    if unit and unit != product.sale_unit:
        if not product.is_generic:
            raise DomainError("L'unité d'un produit déjà en stock ne change plus.")
        product.stock_unit = product.sale_unit = _unit(unit).code
        product.sale_factor = Decimal("1")
    if image:
        product.image = storage.save_upload(image, f"products/{product.id}") or product.image
    if (product.name, product.description, product.image) != before_ai:
        product.ai_review = {}  # fiche modifiée : nouvelle analyse par l'IA
    audit(actor, "product.updated", "product", product.id, before,
          {"name": product.name, "available": product.available, "barcode": product.barcode})
    emit("product.updated", product.id, name=product.name, available=product.available)
    notify_owners(actor, f"Produit modifié : {product.name}", "Fiche produit mise à jour.",
                  link=f"/gestion/catalogue/{product.id}")


def set_prices(actor, product, prices, reason=""):
    """Modification historisée ; les commandes validées gardent leur prix (§7.3)."""
    _require_modifier(actor)
    changed = {}
    for cat, field in PRICE_FIELDS.items():
        if prices.get(cat) in (None, ""):
            continue
        new = money(prices[cat])
        if new < 0:
            raise DomainError("Les prix doivent être positifs.")
        old = getattr(product, field)
        if new != old:
            Session.add(PriceHistory(product_id=product.id, category=cat, old_price=old, new_price=new,
                                     actor_id=actor.id, reason=(reason or "")[:255]))
            setattr(product, field, new)
            changed[cat] = (str(old), str(new))
    if changed:
        audit(actor, "product.prices_changed", "product", product.id, {k: v[0] for k, v in changed.items()},
              {k: v[1] for k, v in changed.items()}, reason)
        emit("product.updated", product.id, prices={k: v[1] for k, v in changed.items()})
        notify_owners(actor, f"Prix modifiés : {product.name}",
                      ", ".join(f"{PRICE_LABELS.get(k, k)} {v[0]} → {v[1]} F" for k, v in changed.items()),
                      link=f"/gestion/catalogue/{product.id}")
    return changed


def add_packaging(actor, product, name, factor):
    _require_modifier(actor)
    name = (name or "").strip()[:60]
    if not name:
        raise DomainError("Nom du conditionnement requis (ex. « Sac 50 kg »).")
    factor = qty(factor, "Quantité par conditionnement")
    if Session.scalar(select(Packaging.id).where(Packaging.product_id == product.id,
                                                 func.lower(Packaging.name) == name.lower())):
        raise Conflict("Ce conditionnement existe déjà pour ce produit.")
    pkg = Packaging(product_id=product.id, name=name, factor=factor)
    Session.add(pkg)
    audit(actor, "packaging.created", "product", product.id, after={"name": name, "factor": factor})
    notify_owners(actor, f"Conditionnement ajouté : {product.name}", f"{name} = {factor}",
                  link=f"/gestion/catalogue/{product.id}")
    return pkg


def add_conversion(actor, from_product, to_product, from_quantity, to_quantity, note=""):
    """Règle explicite (ex. 20 l d'huile vrac → 20 bouteilles d'1 l). Jamais déduite du nom (§5.3)."""
    _require_editor(actor)
    if from_product.id == to_product.id:
        raise DomainError("Choisissez deux références différentes.")
    rule = ConversionRule(from_product_id=from_product.id, to_product_id=to_product.id,
                          from_quantity=qty(from_quantity), to_quantity=qty(to_quantity), note=(note or "")[:255])
    Session.add(rule)
    audit(actor, "conversion.created", "product", from_product.id, after={"to": to_product.id})
    return rule


def get(product_id):
    product = Session.get(Product, product_id)
    if not product:
        raise NotFound("Produit introuvable.")
    return product


def find_by_code(code):
    """Recherche par QR (jeton ou URL /p/…), code-barres ou référence interne (§4.3)."""
    code = (code or "").strip()
    if not code:
        return None
    if "/p/" in code:
        code = code.rstrip("/").rsplit("/p/", 1)[-1]
    return Session.scalar(select(Product).where(or_(Product.qr_token == code, Product.barcode == code,
                                                    Product.sku == code.upper()), Product.archived.is_(False)))


def search(q="", family_id=None, only_available=False, limit=200, generic=False):
    """Produits réels (déjà entrés en stock) ; generic=True : produits génériques seulement ; None : tous."""
    query = select(Product).where(Product.archived.is_(False)).order_by(Product.name)
    if generic is True:
        query = query.where(Product.realized_at.is_(None))
    elif generic is False:
        query = query.where(Product.realized_at.isnot(None))
    if q:
        like = f"%{q.strip().lower()}%"
        query = query.where(or_(func.lower(Product.name).like(like), func.lower(Product.sku).like(like)))
    if family_id:
        query = query.where(Product.family_id == family_id)
    if only_available:
        query = query.where(Product.available.is_(True))
    return Session.scalars(query.limit(limit)).all()


def families():
    return Session.scalars(select(ProductFamily).order_by(ProductFamily.name)).all()


def price_history(product):
    return Session.scalars(select(PriceHistory).where(PriceHistory.product_id == product.id)
                           .order_by(PriceHistory.effective_at.desc())).all()


def price_for_user(product, user):
    """Le serveur seul détermine le tarif applicable (§7.2)."""
    return product.price_for(getattr(user, "commercial_category", "direct"))


def total_stock(product_id):
    return Session.scalar(select(func.coalesce(func.sum(StockBalance.quantity), 0))
                          .where(StockBalance.product_id == product_id)) or 0


def qr_svg(product):
    import segno
    base = current_app.config.get("PUBLIC_BASE_URL") or ""
    buf = io.BytesIO()
    segno.make(f"{base}/p/{product.qr_token}", error="m").save(buf, kind="svg", scale=6, border=2,
                                                              dark="#0142b8", xmldecl=False)
    return buf.getvalue()
