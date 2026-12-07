"""Chaîne verticale du stock et accord du propriétaire sur les sorties d'argent."""
from decimal import Decimal

import pytest

from ytioune.db import Session
from ytioune.services import distribution, inventory, organization, procurement
from ytioune.utils import DomainError, Forbidden


def test_vertical_chain_requests_and_trace(app, world):
    g, com, q, q2 = world["gerant"], world["commune"], world["quartier"], world["quartier2"]
    central, com_loc, qr_loc = world["central"], world["commune_loc"], world["quartier_loc"]
    rice = world["rice"]
    assert inventory.balance(com_loc.id, rice.id) == Decimal("100")  # 400 reçus, 300 dédiés aux quartiers
    assert inventory.balance(qr_loc.id, rice.id) == Decimal("200")

    # On ne saute pas de niveau, on ne remonte pas, et chacun n'opère que son propre stock.
    with pytest.raises(Forbidden):
        distribution.send(g, central, qr_loc, [(rice.id, "5")])
    with pytest.raises(Forbidden):
        distribution.send(world["pm"], central, com_loc, [(rice.id, "5")])
    distribution.receive(com, distribution.send(world["owner"], central, com_loc, [(rice.id, "5")]))  # il peut tout
    with pytest.raises(Forbidden):
        distribution.send(q2, com_loc, qr_loc, [(rice.id, "5")])
    with pytest.raises(DomainError):
        distribution.send(com, com_loc, qr_loc, [(rice.id, "9999")])  # stock insuffisant

    # Le quartier demande, la commune honore en ajustant, le quartier réceptionne avec écart.
    req = distribution.request_restock(q, qr_loc, [(rice.id, "60")], "Forte demande")
    assert req.supplier_location_id == com_loc.id
    tr = distribution.fulfill(com, req, {rice.id: "50"}, transport="moto", carrier="Moussa")
    assert req.status == "fulfilled" and tr.request_id == req.id and tr.carrier == "Moussa"
    line = tr.lines[0]
    distribution.receive(q, tr, {line.id: "48"})
    assert inventory.balance(qr_loc.id, rice.id) == Decimal("248")
    assert inventory.balance(com_loc.id, rice.id) == Decimal("55")
    assert tr.received_by_id == q.id and line.received_quantity == Decimal("48")

    req2 = distribution.request_restock(com, com_loc, [(rice.id, "10")])
    with pytest.raises(DomainError):
        distribution.reject(g, req2, "")  # motif obligatoire
    distribution.reject(g, req2, "Stock réservé aux autres communes")
    assert req2.status == "rejected"

    # Trace côté département : composition, date, moyen, destinataire, réception.
    trace = distribution.trace([central])
    assert trace and all(t.source_id == central.id or t.destination_id == central.id for t in trace)
    assert trace[-1].transport == "vehicule" and trace[-1].status == "received"

    # Le responsable de point voit en temps réel le stock de son quartier, sans pouvoir l'opérer.
    assert qr_loc in inventory.locations_for(world["pm"]) and qr_loc not in distribution.managed_levels(world["pm"])
    assert inventory.rebuild_check() == []


def test_owner_opens_official_department_with_manager(app, world, monkeypatch):
    monkeypatch.setattr("ytioune.services.identity.mailer.send_email", lambda *a, **k: None)
    owner = world["owner"]
    with pytest.raises(DomainError):
        organization.create_department(owner, "Paris")
    with pytest.raises(Forbidden):
        organization.create_department(world["gerant"], "Thiès")
    dep = organization.create_department(owner, "thies", "gerant.thies@test.local", "http://x")
    assert dep.name == "Thiès"
    assert "Thiès" not in sum(organization.available_departments().values(), [])
    from sqlalchemy import select
    from ytioune.models import User
    user = Session.scalar(select(User).where(User.email == "gerant.thies@test.local"))
    assert any(r.role == "department_manager" and r.scope_id == dep.id for r in user.roles)
    with pytest.raises(DomainError):
        organization.create_commune(owner, dep.id, "Pikine")  # pas une commune du département de Thiès
    com = organization.create_commune(owner, dep.id, "pout")
    assert com.name == "Pout"
    assert organization.commune_location(com.id).kind == "commune"
    assert organization.quartier_location(organization.create_quartier(owner, com.id, "Keur Ndiaye").id)


def test_advance_needs_owner_approval(app, world):
    own = procurement.issue_advance(world["owner"], {"department_id": world["dep"].id, "amount": "1000",
                                                    "source": "caisse_centrale", "purpose": "Achat urgent"})
    assert own.status == "open"  # le propriétaire n'a pas à s'autoriser lui-même
    g, owner = world["gerant"], world["owner"]
    adv = procurement.issue_advance(g, {"department_id": world["dep"].id, "amount": "300000",
                                        "source": "caisse_centrale", "purpose": "Achat de riz au marché"})
    assert adv.status == "requested"
    with pytest.raises(Forbidden):
        procurement.decide_advance(g, adv, True)
    with pytest.raises(DomainError):
        procurement.settle_advance(g, adv, "0", "caisse_centrale")  # pas encore sortie
    procurement.decide_advance(owner, adv, True)
    assert adv.status == "open" and adv.approved_by_id == owner.id


def test_chain_pages_render_for_each_role(app, world):
    from .conftest import login
    from ytioune.models import PurchaseLine  # noqa: F401
    g = world["gerant"]
    inv = procurement.new_draft(g)
    procurement.set_supplier(g, inv, {"supplier_id": world["supplier"].id})
    procurement.add_line(g, inv, {"product_id": world["rice"].id, "pack_count": "2", "qty_per_pack": "50",
                                  "price_per_pack": "17500", "direct_price": "450", "transformer_price": "420",
                                  "reseller_price": "410"})
    procurement.submit_invoice(g, inv)
    Session.commit()
    for email, expect in (("gerant@test.local", "Dédier du stock"), ("commune@test.local", "Demander un réassort"),
                          ("quartier@test.local", "Demander un réassort"), ("point@test.local", "Stock quartier"),
                          ("direction@test.local", "Traçabilité des envois")):
        c = app.test_client()
        login(c, email)
        page = c.get("/gestion/repartition")
        assert page.status_code == 200 and expect in page.get_data(as_text=True), email
    owner = app.test_client()
    login(owner, "direction@test.local")
    html = owner.get(f"/gestion/achats/{inv.id}").get_data(as_text=True)
    assert "Autoriser l'achat" in html and "Soumettre au propriétaire" not in html
    assert "Ouvrir le département" in owner.get("/gestion/organisation").get_data(as_text=True)
    assert owner.post(f"/gestion/achats/{inv.id}", data={"action": "approve"}).status_code == 302
    Session.remove()
    from ytioune.models import PurchaseInvoice
    assert Session.get(PurchaseInvoice, inv.id).status == "validated"


def test_purchases_page_explains_who_creates_invoices(app, world):
    from .conftest import login
    owner, gerant = app.test_client(), app.test_client()
    login(owner, "direction@test.local")
    login(gerant, "gerant@test.local")
    html = owner.get("/gestion/achats").get_data(as_text=True)
    assert "Nouvelle facture" in html and "Vos propres factures sont enregistrées directement" in html
    assert "Nouvelle facture" in gerant.get("/gestion/achats").get_data(as_text=True)
