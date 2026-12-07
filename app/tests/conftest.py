import os
from datetime import date

import pytest
from werkzeug.security import generate_password_hash

from ytioune import create_app
from ytioune.db import Session
from ytioune.models import RoleAssignment, User
from ytioune.utils import utcnow

PWD = "motdepasse-test-2026"


@pytest.fixture
def app(tmp_path):
    app = create_app(
        TESTING=True, ENV="testing", SECRET_KEY="t" * 40, WTF_CSRF_ENABLED=False,
        DATABASE_URL=f"sqlite:///{tmp_path}/ops.sqlite3",
        ACCOUNTING_DATABASE_URL=f"sqlite:///{tmp_path}/acc.sqlite3", ACCOUNTING_URL="",
        STORAGE_PATH=str(tmp_path / "storage"), PUBLIC_BASE_URL="http://test.local",
        # Compte système « dashwood » (bootstrap) ; le propriétaire « direction » est un compte distinct (ci-dessous).
        OWNER_EMAIL="systeme@test.local", OWNER_PSEUDO="dashwood", OWNER_PASSWORD=PWD, OWNER_NAME="Admin Système",
        SERVICE_TOKEN="s" * 40, WAVE_WEBHOOK_SECRET="w" * 40, REDIS_URL="", KAFKA_BROKERS="",
    )
    os.environ["STORAGE_BACKEND"] = "local"
    from ytioune.web.helpers import LIMITERS
    with app.app_context():
        for limiter in LIMITERS:
            limiter.reset()
        owner = make_user("direction@test.local", [("owner", "global", None)])
        owner.first_name, owner.last_name = "Awa", "Diop"
        Session.commit()
        yield app
        Session.remove()


@pytest.fixture
def client(app):
    return app.test_client()


def make_user(email, roles=(), category="direct"):
    user = User(email=email, pseudo=email.split("@")[0].replace(".", "_"), password_hash=generate_password_hash(PWD),
                state="active", email_verified_at=utcnow(), phone_verified_at=utcnow(), first_name="Test",
                last_name=email.split("@")[0], phone="+221770000001", commercial_category=category,
                photo=f"photos/users/{email.split('@')[0]}.png")
    Session.add(user)
    Session.flush()
    for role, scope_type, scope_id in roles:
        Session.add(RoleAssignment(user_id=user.id, role=role, scope_type=scope_type, scope_id=scope_id,
                                   status="active"))
    Session.flush()
    Session.refresh(user)
    return user


@pytest.fixture
def world(app):
    """Organisation complète : département, commune, quartier, point, acteurs, produits, stock central."""
    from ytioune.services import catalog, identity, organization, procurement
    owner = Session.scalar(__import__("sqlalchemy").select(User).where(User.email == "direction@test.local"))
    dep = organization.create_department(owner, "Dakar")
    com = organization.create_commune(owner, dep.id, "Grand Yoff")
    qr = organization.create_quartier(owner, com.id, "Thiaroye")
    qr2 = organization.create_quartier(owner, com.id, "Guinaw Rail")
    point = organization.create_point(owner, qr.id, {"name": "Marché", "wave_account": "+221771112233",
                                                     "orange_money_account": "+221781112233"})
    point2 = organization.create_point(owner, qr2.id, {"name": "Gare", "wave_account": "+221771119999"})
    w = {"owner": owner, "dep": dep, "com": com, "qr": qr, "qr2": qr2, "point": point, "point2": point2}
    w["gerant"] = make_user("gerant@test.local", [("department_manager", "department", dep.id)])
    w["commune"] = make_user("commune@test.local", [("commune_manager", "commune", com.id)])
    w["quartier"] = make_user("quartier@test.local", [("quartier_manager", "quartier", qr.id)])
    w["quartier2"] = make_user("quartier2@test.local", [("quartier_manager", "quartier", qr2.id)])
    w["pm"] = make_user("point@test.local", [("point_manager", "point", point.id)])
    w["pm2"] = make_user("point2@test.local", [("point_manager", "point", point2.id)])
    w["agent"] = make_user("agent@test.local", [("field_agent", "quartier", qr.id)])
    w["accountant"] = make_user("compta@test.local", [("accountant", "global", None)])
    w["client"] = make_user("client@test.local")
    identity.affiliate(w["client"], point, w["agent"], "test", initial=True)
    rice = catalog.create_product(w["gerant"], {"name": "Riz brisé", "stock_unit": "kg", "sale_unit": "kg",
                                          "direct_price": "450", "transformer_price": "420", "reseller_price": "410"})
    oil = catalog.create_product(w["gerant"], {"name": "Huile vrac", "stock_unit": "l", "sale_unit": "l",
                                         "direct_price": "1300", "transformer_price": "1220", "reseller_price": "1200"})
    bottle = catalog.create_product(w["gerant"], {"name": "Huile bouteille 1 l", "stock_unit": "bouteille",
                                            "sale_unit": "bouteille", "direct_price": "1400",
                                            "transformer_price": "1320", "reseller_price": "1300"})
    w.update(rice=rice, oil=oil, bottle=bottle)
    g = w["gerant"]
    sup = procurement.create_supplier(g, {"name": "Grossiste"})
    central = organization.central_location(dep.id)
    inv = procurement.create_invoice(g, sup.id, central.id, date.today())
    procurement.add_line(g, inv, {"product_id": rice.id, "pack_count": "10", "qty_per_pack": "50",
                                      "price_per_pack": "17500", "direct_price": "450", "transformer_price": "420",
                                      "reseller_price": "410"})
    procurement.add_line(g, inv, {"product_id": oil.id, "pack_count": "5", "qty_per_pack": "20",
                                      "price_per_pack": "22000", "direct_price": "1300", "transformer_price": "1220",
                                      "reseller_price": "1200"})
    procurement.add_expense(g, inv, "transport", "10000")
    procurement.submit_invoice(g, inv)
    procurement.validate_invoice(owner, inv)  # autorisation du propriétaire : stock du département chargé
    w.update(supplier=sup, central=central, invoice=inv, point_loc=organization.location_for_point(point.id))
    # Chaîne verticale : département → commune → quartiers (le quartier sert ensuite ses points à la commande).
    from ytioune.services import distribution
    com_loc, qr_loc, qr2_loc = (organization.commune_location(com.id), organization.quartier_location(qr.id),
                                organization.quartier_location(qr2.id))
    tr = distribution.send(g, central, com_loc, [(rice.id, "400"), (oil.id, "80")], transport="vehicule")
    distribution.receive(w["commune"], tr)
    for q_loc, who, r, o in ((qr_loc, w["quartier"], "200", "40"), (qr2_loc, w["quartier2"], "100", "20")):
        tr = distribution.send(w["commune"], com_loc, q_loc, [(rice.id, r), (oil.id, o)])
        distribution.receive(who, tr)
    w.update(commune_loc=com_loc, quartier_loc=qr_loc, quartier2_loc=qr2_loc)
    Session.commit()
    return w


def login(client, email, password=PWD):
    pseudo = email.split("@")[0].replace(".", "_") if "@" in email else email
    if "@" in email:  # la connexion se fait par nom d'utilisateur : on retrouve celui du compte
        from sqlalchemy import func, select
        from ytioune.db import Session
        from ytioune.models import User
        found = Session.scalar(select(User.pseudo).where(func.lower(User.email) == email.lower()))
        pseudo = found or pseudo
    return client.post("/connexion", data={"identifier": pseudo, "password": password})


PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4"
       b"\x89\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82")


def png(name="photo.png"):
    """Petite image PNG valide (fichier envoyé)."""
    import io
    from werkzeug.datastructures import FileStorage
    return FileStorage(stream=io.BytesIO(PNG), filename=name, content_type="image/png")
