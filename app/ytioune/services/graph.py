"""Relations Y-Thioune projetées dans ArangoDB (pile de données Cons : PostgreSQL + ArangoDB + SeaweedFS).

PostgreSQL reste la source de vérité ; ArangoDB reçoit une **projection des relations** entre entités, réconciliée
par le worker (socle.graph). Elle peut être reconstruite à tout moment (`rebuild`). Seuls des identifiants et des
attributs non sensibles sont copiés : jamais d'e-mail, de téléphone, de nom de personne, de secret ni de montant
de paiement.
"""
from ..db import Session
from ..models import (
    Affiliation, Commune, Department, Lot, Merchant, MerchantContract,
    Order, OrderLine, Point, Product, ProductFamily, Quartier,
    Sale, SaleLine, StockBalance, StockLocation, Supplier, User)
from ..socle import graph as g
from ..socle.graph import Edge as E, Vertex as V

GRAPH = "ytioune"

VERTICES = [
    V("users", User, ('state', 'commercial_category')),
    V("departments", Department, ('name', 'code')),
    V("communes", Commune, ('name', 'code')),
    V("quartiers", Quartier, ('name', 'code')),
    V("points", Point, ('code', 'name', 'active')),
    V("merchants", Merchant, ('kind', 'activity', 'status')),
    V("contracts", MerchantContract, ('regime', 'status', 'signed_at')),
    V("families", ProductFamily, ('name', 'category')),
    V("products", Product, ('name', 'sku', 'available', 'archived')),
    V("suppliers", Supplier, ('name', 'active')),
    V("locations", StockLocation, ('kind', 'name', 'active')),
    V("orders", Order, ('number', 'category', 'status', 'created_at')),
    V("sales", Sale, ('number', 'channel', 'category', 'status', 'created_at')),
]

EDGES = [
    E("in_department", Commune, "communes", "id", "departments", "department_id", ()),
    E("in_commune", Quartier, "quartiers", "id", "communes", "commune_id", ()),
    E("point_in", Point, "points", "id", "quartiers", "quartier_id", ()),
    E("affiliated", Affiliation, "users", "customer_id", "points", "point_id", ('active', 'initial')),
    E("is_user", Merchant, "merchants", "id", "users", "user_id", ()),
    E("merchant_in", Merchant, "merchants", "id", "quartiers", "quartier_id", ()),
    E("served_by", Merchant, "merchants", "id", "points", "contact_point_id", ()),
    E("contracted", MerchantContract, "merchants", "merchant_id", "contracts", "id", ()),
    E("in_family", Product, "products", "id", "families", "family_id", ()),
    E("supplied", Lot, "suppliers", "supplier_id", "products", "product_id", ()),
    E("location_of_point", StockLocation, "locations", "id", "points", "point_id", ()),
    E("location_of_merchant", StockLocation, "locations", "id", "merchants", "merchant_id", ()),
    E("location_in", StockLocation, "locations", "id", "departments", "department_id", ()),
    E("stocked", StockBalance, "locations", "location_id", "products", "product_id", ()),
    E("ordered", Order, "users", "customer_id", "orders", "id", ()),
    E("order_at", Order, "orders", "id", "points", "point_id", ()),
    E("contains", OrderLine, "orders", "order_id", "products", "product_id", ('quantity',)),
    E("sold_at", Sale, "sales", "id", "points", "point_id", ()),
    E("sold_to_merchant", Sale, "sales", "id", "merchants", "merchant_id", ()),
    E("sale_contains", SaleLine, "sales", "sale_id", "products", "product_id", ('quantity',)),
    E("fulfils", Sale, "sales", "id", "orders", "order_id", ()),
]


def sync():
    return g.scheduled(Session, GRAPH, VERTICES, EDGES)


def rebuild():
    return g.rebuild(Session, GRAPH, VERTICES, EDGES)


def stats():
    return g.stats(VERTICES, EDGES)


def neighbors(collection, key, depth=1):
    return g.neighbors(GRAPH, f"{collection}/{g.key(key)}", depth)


def export(dest_dir):
    return g.export(dest_dir, VERTICES, EDGES)
