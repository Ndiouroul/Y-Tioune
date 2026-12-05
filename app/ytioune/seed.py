"""Données de démonstration (développement uniquement : refusé en production).

Comptes créés (mot de passe commun : demo-ythioune-2026) :
  direction@demo.local, gerant@demo.local, quartier@demo.local, point@demo.local,
  agent@demo.local, client@demo.local, revendeur@demo.local
"""
from datetime import date

from sqlalchemy import func, select
from werkzeug.security import generate_password_hash

from .db import Session
from .models import RoleAssignment, User
from .services import catalog, identity, merchants, organization, procurement
from .utils import utcnow

PASSWORD = "demo-ythioune-2026"


def _user(email, pseudo, first, last, category="direct", owner=False):
    user = Session.scalar(select(User).where(User.email == email))
    if user:
        return user
    base, n = pseudo, 1
    while Session.scalar(select(User.id).where(func.lower(User.pseudo) == pseudo.lower())):
        n += 1
        pseudo = f"{base}{n}"  # pseudo déjà pris (ex. compte DASH_USER) : suffixe, sans écraser personne
    user = User(email=email, pseudo=pseudo, password_hash=generate_password_hash(PASSWORD), state="active",
                email_verified_at=utcnow(), phone_verified_at=utcnow(), first_name=first, last_name=last,
                phone="+221770000000", commercial_category=category, is_owner=owner)
    Session.add(user)
    Session.flush()
    return user


def _role(user, role, scope_type, scope_id):
    Session.add(RoleAssignment(user_id=user.id, role=role, scope_type=scope_type, scope_id=scope_id, status="active"))
    Session.flush()
    Session.refresh(user)


def seed_demo():
    if Session.scalar(select(User.id).where(User.email == "direction@demo.local")):
        return
    catalog.ensure_units()
    owner = _user("direction@demo.local", "direction", "Awa", "Diop", owner=True)
    _role(owner, "owner", "global", None)
    dep = organization.create_department(owner, "Dakar")
    com = organization.create_commune(owner, dep.id, "Pikine")
    qr = organization.create_quartier(owner, com.id, "Thiaroye")
    point = organization.create_point(owner, qr.id, {"name": "Marché Thiaroye", "address": "Face au marché",
                                                     "wave_account": "+221771112233",
                                                     "orange_money_account": "+221781112233"})
    gerant = _user("gerant@demo.local", "gerant", "Moussa", "Fall")
    _role(gerant, "department_manager", "department", dep.id)
    quartier = _user("quartier@demo.local", "quartier", "Fatou", "Sarr")
    _role(quartier, "quartier_manager", "quartier", qr.id)
    pm = _user("point@demo.local", "point", "Ibrahima", "Ndiaye")
    _role(pm, "point_manager", "point", point.id)
    agent = _user("agent@demo.local", "agent", "Khady", "Ba")
    _role(agent, "field_agent", "quartier", qr.id)
    client = _user("client@demo.local", "client", "Mariama", "Sow")
    identity.affiliate(client, point, agent, "Démonstration", initial=True)

    rice = catalog.create_product(owner, {"name": "Riz brisé (kg)", "stock_unit": "kg", "sale_unit": "kg",
                                          "direct_price": "450", "transformer_price": "420", "reseller_price": "410"})
    oil = catalog.create_product(owner, {"name": "Huile végétale vrac (l)", "stock_unit": "l", "sale_unit": "l",
                                         "direct_price": "1300", "transformer_price": "1220",
                                         "reseller_price": "1200"})
    bottle = catalog.create_product(owner, {"name": "Huile végétale bouteille 1 l", "stock_unit": "bouteille",
                                            "sale_unit": "bouteille", "direct_price": "1400",
                                            "transformer_price": "1320", "reseller_price": "1300"})
    sugar = catalog.create_product(owner, {"name": "Sucre en poudre (kg)", "stock_unit": "kg", "sale_unit": "kg",
                                           "direct_price": "700", "transformer_price": "660",
                                           "reseller_price": "650"})
    catalog.add_packaging(owner, rice, "Sac 50 kg", "50")
    catalog.add_packaging(owner, oil, "Bidon 20 l", "20")
    catalog.add_packaging(owner, sugar, "Sac 25 kg", "25")
    catalog.add_conversion(owner, oil, bottle, "20", "20", "Conditionnement d'un bidon en bouteilles d'1 l")

    sup = procurement.create_supplier(owner, {"name": "Grossiste du Port", "phone": "+221338000000"})
    central = organization.central_location(dep.id)
    inv = procurement.create_invoice(owner, sup.id, central.id, date.today(), "BL-001")
    procurement.add_line(owner, inv, {"product_id": rice.id, "pack_count": "10", "qty_per_pack": "50",
                                      "price_per_pack": "17500", "packaging_label": "Sac 50 kg"})
    procurement.add_line(owner, inv, {"product_id": oil.id, "pack_count": "10", "qty_per_pack": "20",
                                      "price_per_pack": "22000", "packaging_label": "Bidon 20 l"})
    procurement.add_line(owner, inv, {"product_id": sugar.id, "pack_count": "8", "qty_per_pack": "25",
                                      "price_per_pack": "14000", "packaging_label": "Sac 25 kg"})
    procurement.add_expense(owner, inv, "transport", "15000", "Camion port → dépôt")
    procurement.validate_invoice(owner, inv)

    _user("revendeur@demo.local", "revendeur", "Ousmane", "Kane", category="reseller")
    merchants.recruit(quartier, {"quartier_id": qr.id, "kind": "reseller", "business_name": "Boutique Kane",
                                 "email": "revendeur@demo.local", "contact_point_id": point.id,
                                 "regime": "consignment", "initial_amount": "150000", "payment_terms_days": "15"},
                      "http://localhost")
    Session.flush()
