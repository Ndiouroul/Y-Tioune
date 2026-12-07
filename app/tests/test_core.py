"""Identité, organisation, catalogue, achats et stocks."""
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from ytioune.db import Session
from ytioune.models import ActivationToken, StockMovement, User
from ytioune.services import access, catalog, identity, inventory, organization, procurement
from ytioune.utils import DomainError, Forbidden, utcnow

from .conftest import make_user, png


def test_system_account_is_not_owner(app):
    """dashwood : créé au bootstrap, aucun rôle métier ; le propriétaire est un compte distinct."""
    system = Session.scalar(select(User).where(User.is_system.is_(True)))
    assert system.pseudo == "dashwood" and not system.is_owner and not system.roles
    identity.ensure_system_account(app.config)  # rejoué : rien ne change
    assert Session.scalar(select(func.count()).select_from(User).where(User.is_system.is_(True))) == 1
    owner = Session.scalar(select(User).where(User.email == "direction@test.local"))
    assert access.has_role(owner, "owner") and not owner.is_system


def test_generic_product_becomes_real_at_first_purchase(app, world):
    """Produit générique (nom + unité) : absent du catalogue jusqu'à la première facture validée."""
    owner, gerant = world["owner"], world["gerant"]
    with pytest.raises(Forbidden):  # entrée des produits : propriétaire ou gérant, pas les autres responsables
        catalog.create_generic(world["quartier"], {"name": "Oignon", "unit": "kg"})
    onion = catalog.create_generic(gerant, {"name": "Oignon", "unit": "kg"})
    assert onion.is_generic and onion not in catalog.search() and onion in catalog.search(generic=True)
    with pytest.raises(DomainError):
        catalog.create_generic(gerant, {"name": "oignon", "unit": "kg"})  # doublon
    with pytest.raises(Forbidden):
        procurement.create_invoice(world["commune"], world["supplier"].id, world["central"].id, date.today())
    inv = procurement.create_invoice(gerant, world["supplier"].id, world["central"].id, date.today())
    procurement.add_line(gerant, inv, {"product_id": onion.id, "packaging_label": "Sac 25 kg", "pack_count": "10",
                                      "qty_per_pack": "25", "price_per_pack": "9000", "direct_price": "450",
                                      "transformer_price": "430", "reseller_price": "420"})
    assert onion.is_generic  # facture non validée
    with pytest.raises(DomainError):
        procurement.validate_invoice(owner, inv)  # non soumise par le gérant
    procurement.submit_invoice(gerant, inv)
    with pytest.raises(Forbidden):
        procurement.validate_invoice(gerant, inv)  # seul le propriétaire autorise la dépense
    assert onion.is_generic and catalog.total_stock(onion.id) == 0  # rien en stock avant l'autorisation
    procurement.validate_invoice(owner, inv)
    assert not onion.is_generic and onion in catalog.search()
    assert catalog.total_stock(onion.id) == 250
    # Le propriétaire peut tout faire lui-même : sa propre facture est enregistrée directement.
    garlic = catalog.create_generic(owner, {"name": "Ail", "unit": "kg"})
    own = procurement.new_draft(owner)
    procurement.set_supplier(owner, own, {"supplier_id": world["supplier"].id})
    procurement.add_line(owner, own, {"product_id": garlic.id, "pack_count": "2", "qty_per_pack": "10",
                                      "price_per_pack": "20000", "direct_price": "2500",
                                      "transformer_price": "2400", "reseller_price": "2300"})
    inv2, _ = procurement.submit_invoice(owner, own)
    assert inv2.status == "validated" and catalog.total_stock(garlic.id) == 20


def test_bot_main_customer_activation_and_phone(app, world, monkeypatch):
    sent = {}
    monkeypatch.setattr("ytioune.services.identity.mailer.send_email",
                        lambda to, subject, tpl, **ctx: sent.update(link=ctx.get("link")))
    user = identity.create_customer(world["agent"], "nouveau@test.local", world["point"].id, "http://x")
    assert user.state == "pending_activation" and user.pseudo is None and user.password_hash is None
    token = sent["link"].rsplit("/", 1)[-1]
    with pytest.raises(DomainError):
        identity.activate(token, "ab", "abc12345", "abc12345")  # pseudo trop court
    identity.activate(token, "nouveau", "abc12345", "abc12345")
    assert user.state == "active_incomplete"
    with pytest.raises(DomainError):
        identity.activate(token, "nouveau2", "abc12345", "abc12345")  # lien à usage unique
    with pytest.raises(DomainError):  # photo de profil obligatoire
        identity.complete_profile(user, {"first_name": "Nd", "last_name": "Fall", "phone": "+221770001122"})
    identity.complete_profile(user, {"first_name": "Nd", "last_name": "Fall", "phone": "+221770001122"}, png())
    assert user.photo.startswith("photos/users/")
    assert user.state == "active" and user.phone_verified_at is None  # opérationnel ; vérification facultative
    _, code = identity.start_phone_verification(user)
    with pytest.raises(DomainError):
        identity.confirm_phone(user, "000000" if code != "000000" else "111111")
    identity.confirm_phone(user, code)
    assert user.state == "active" and user.phone_verified_at  # vérifié plus tard, le compte reste actif
    assert identity.current_affiliation(user).point_id == world["point"].id


def test_agent_cannot_create_customer_outside_quartier(app, world):
    with pytest.raises(Forbidden):
        identity.create_customer(world["agent"], "x@test.local", world["point2"].id, "http://x")


def test_staff_creation_chain_and_validation(app, world, monkeypatch):
    monkeypatch.setattr("ytioune.services.identity.mailer.send_email", lambda *a, **k: None)
    with pytest.raises(Forbidden):  # un responsable de quartier ne crée pas de gérant
        identity.create_staff(world["quartier"], "g2@test.local", "department_manager", world["dep"].id, "http://x")
    user, ra = identity.create_staff(world["quartier"], "pm3@test.local", "point_manager", world["point"].id, "http://x")
    assert ra.status == "active"
    _, ra2 = identity.create_staff(world["gerant"], "pm4@test.local", "point_manager", world["point"].id, "http://x")
    assert ra2.status == "pending_validation"
    with pytest.raises(Forbidden):
        identity.validate_role(world["quartier2"], ra2)
    identity.validate_role(world["quartier"], ra2)
    assert ra2.status == "active"


def test_disable_and_reactivate(app, world):
    with pytest.raises(Forbidden):
        identity.change_account_state(world["quartier2"], world["pm"], "disabled", "test")
    identity.change_account_state(world["quartier"], world["pm"], "disabled", "Absence prolongée")
    with pytest.raises(Forbidden):
        identity.authenticate("point", "motdepasse-test-2026")
    identity.change_account_state(world["quartier"], world["pm"], "active", "Retour")
    assert identity.authenticate("point", "motdepasse-test-2026").state == "active"


def test_purchase_costs_and_idempotent_validation(app, world):
    inv = world["invoice"]
    # 175 000 + 110 000 de marchandises, 10 000 de frais répartis au prorata
    assert inv.goods_total == Decimal("285000.00") and inv.total == Decimal("295000.00")
    rice_line = next(l for l in inv.lines if l.product_id == world["rice"].id)
    assert rice_line.total_qty == Decimal("500") and rice_line.allocated_expenses == Decimal("6140.35")
    assert world["rice"].avg_cost == (Decimal("181140.35") / 500).quantize(Decimal("0.0001"))
    before = Session.scalar(select(func.count()).select_from(StockMovement))
    _, created = procurement.validate_invoice(world["owner"], inv)
    assert created is False
    assert Session.scalar(select(func.count()).select_from(StockMovement)) == before
    # 500 kg achetés, 400 dédiés à la commune : le département n'en garde que 100 (et la trace des envois).
    assert inventory.balance(world["central"].id, world["rice"].id) == Decimal("100")


def test_point_manager_cannot_buy(app, world):
    with pytest.raises(Forbidden):
        procurement.create_invoice(world["pm"], world["supplier"].id, world["central"].id, date.today())


def test_transfer_with_partial_reception_becomes_loss(app, world):
    tr = inventory.ship(world["gerant"], world["central"], world["point_loc"], [(world["rice"], "100")])
    transit = organization.transit_location(world["dep"].id)
    assert inventory.balance(transit.id, world["rice"].id) == Decimal("100")
    inventory.receive(world["pm"], tr, {tr.lines[0].id: "98"}, "2 kg manquants")
    assert inventory.balance(world["point_loc"].id, world["rice"].id) == Decimal("98")
    assert inventory.balance(transit.id, world["rice"].id) == Decimal("0")
    assert inventory.rebuild_check() == []


def test_negative_stock_refused(app, world):
    with pytest.raises(DomainError):
        inventory.declare_loss(world["pm"], world["point_loc"], world["rice"], "5", "loss", "test")


def test_inventory_count_regularizes(app, world):
    count = inventory.open_count(world["gerant"], world["central"])
    values = {l.id: (l.theoretical - 2 if l.product_id == world["rice"].id else l.theoretical) for l in count.lines}
    with pytest.raises(DomainError):
        inventory.record_counts(world["gerant"], count, values)
        inventory.validate_count(world["gerant"], count)  # manquant non justifié
    reasons = {l.id: "Sacs abîmés" for l in count.lines}
    inventory.record_counts(world["gerant"], count, values, reasons)
    value = inventory.validate_count(world["gerant"], count)
    assert value < 0 and inventory.balance(world["central"].id, world["rice"].id) == Decimal("98")
    assert inventory.rebuild_check() == []


def test_conditioning_rule(app, world):
    rule = catalog.add_conversion(world["gerant"], world["oil"], world["bottle"], "20", "20")
    Session.flush()
    inventory.condition(world["gerant"], world["central"], rule, "1")  # 20 l restés au département
    assert inventory.balance(world["central"].id, world["oil"].id) == Decimal("0")
    assert inventory.balance(world["central"].id, world["bottle"].id) == Decimal("20")
    assert world["bottle"].avg_cost == world["oil"].avg_cost


def test_prices_history_and_server_side_category(app, world):
    with pytest.raises(Forbidden):  # modification d'un produit : propriétaire ou gérant du département
        catalog.set_prices(world["quartier"], world["rice"], {"direct": "475"}, "Hausse")
    catalog.set_prices(world["gerant"], world["rice"], {"direct": "475"}, "Hausse")
    assert world["rice"].direct_price == Decimal("475")
    assert len(catalog.price_history(world["rice"])) == 4
    reseller = make_user("rev@test.local", category="reseller")
    assert catalog.price_for_user(world["rice"], reseller) == Decimal("410")
    with pytest.raises(Forbidden):
        catalog.set_prices(world["pm"], world["rice"], {"direct": "1"})


def test_activation_token_hashed(app, world, monkeypatch):
    monkeypatch.setattr("ytioune.services.identity.mailer.send_email", lambda *a, **k: None)
    user = identity.create_customer(world["agent"], "h@test.local", world["point"].id, "http://x")
    tok = Session.scalar(select(ActivationToken).where(ActivationToken.user_id == user.id))
    assert len(tok.token_hash) == 64


def test_phone_code_delivery_chain(app, world, monkeypatch):
    """WhatsApp d'abord, puis SMS, puis email (repli) ; sans canal en production : envoi refusé."""
    from ytioune.services import mailer
    from ytioune.socle import whatsapp
    user = world["client"]
    user.phone_verified_at = None
    app.config["TESTING"] = False  # exercer la vraie chaîne d'envoi (sans réseau)
    calls = []
    monkeypatch.setattr(whatsapp, "send_code", lambda cfg, phone, code: calls.append("wa") or True)
    pv, code = identity.start_phone_verification(user)
    assert pv.channel == "whatsapp" and calls == ["wa"]
    monkeypatch.setattr(whatsapp, "send_code", lambda cfg, phone, code: False)
    monkeypatch.setattr(mailer, "send_sms", lambda phone, text: True)
    assert identity.start_phone_verification(user)[0].channel == "sms"
    monkeypatch.setattr(mailer, "send_sms", lambda phone, text: False)
    sent = {}
    monkeypatch.setattr(mailer, "send_email", lambda to, subject, tpl, **ctx: sent.update(to=to, body=ctx["body"]) or True)
    pv, code = identity.start_phone_verification(user)
    assert pv.channel == "email" and sent["to"] == user.email and code in sent["body"]
    identity.confirm_phone(user, code)
    assert user.phone_verified_at
    monkeypatch.setattr(mailer, "send_email", lambda *a, **k: False)
    app.config["ENV"] = "production"
    with pytest.raises(DomainError):
        identity.start_phone_verification(user)


def test_bootstrap_activates_complete_profiles(app, world):
    user = make_user("attente@test.local")
    user.state, user.phone_verified_at, user.photo = "active_incomplete", None, ""
    Session.flush()
    assert identity.activate_complete_profiles() == 0  # sans photo : reste incomplet
    user.photo = "photos/users/x.png"
    Session.flush()
    assert identity.activate_complete_profiles() == 1 and user.state == "active"
    assert identity.activate_complete_profiles() == 0  # idempotent


def test_activation_link_can_be_resent(app, world, monkeypatch):
    """Lien expiré ou jamais reçu : un nouveau lien part à l'adresse du compte ; silencieux et limité."""
    from datetime import timedelta
    sent = []
    monkeypatch.setattr("ytioune.services.identity.mailer.send_email",
                        lambda to, subject, tpl, **ctx: sent.append((to, ctx.get("link"))))
    user = identity.create_customer(world["agent"], "lent@test.local", world["point"].id, "http://x")
    first = sent[-1][1].rsplit("/", 1)[-1]
    tok = Session.scalar(select(ActivationToken).where(ActivationToken.user_id == user.id))
    tok.expires_at = tok.created_at = utcnow() - timedelta(days=4)  # lien expiré
    with pytest.raises(DomainError):
        identity.get_activation(first)
    assert identity.resend_from_token(first, "http://x") is True
    assert sent[-1][0] == "lent@test.local"
    assert identity.resend_by_email("lent@test.local", "http://x") is False  # moins de 2 min : pas de rafale
    second = sent[-1][1].rsplit("/", 1)[-1]
    identity.activate(second, "lent_user", "abc12345", "abc12345")
    assert user.state == "active_incomplete"
    assert identity.resend_by_email("lent@test.local", "http://x") is False  # déjà activé
    assert identity.resend_by_email("inconnu@test.local", "http://x") is False  # compte inconnu : silencieux
    with pytest.raises(DomainError):
        identity.resend_by_email("pas-un-email", "http://x")


def test_structured_invoice_and_fifo_lots(app, world):
    """Facture vide puis fournisseur, produit (sac de 25 kg, 3 prix de vente), pièce ; deux lots à prix différents :
    le plus ancien est vendu d'abord, puis le prix courant passe au lot suivant."""
    from ytioune.models import Lot
    from ytioune.services import inventory, sales
    gerant, owner = world["gerant"], world["owner"]
    onion = catalog.create_generic(gerant, {"name": "Oignon", "unit": "kg"})
    catalog.update_product(gerant, onion, {"name": "Oignon violet", "unit": "kg", "description": "Galmi"})
    with pytest.raises(Forbidden):
        catalog.update_product(world["commune"], onion, {"name": "Autre"})

    def buy(price_bag, direct):
        inv = procurement.new_draft(gerant)
        assert inv.supplier_id is None and not inv.lines
        assert procurement.new_draft(gerant).id == inv.id  # brouillon vide repris
        with pytest.raises(DomainError):
            procurement.submit_invoice(gerant, inv)  # pas de fournisseur
        procurement.set_supplier(gerant, inv, {"supplier_id": world["supplier"].id})
        procurement.add_line(gerant, inv, {"product_id": onion.id, "packaging_label": "Sac", "pack_count": "10",
                                           "qty_per_pack": "25", "sale_unit": "kg", "price_per_pack": price_bag,
                                           "direct_price": direct, "transformer_price": "700",
                                           "reseller_price": "650"})
        procurement.attach_document(gerant, inv, "private/document/facture.pdf")
        procurement.submit_invoice(gerant, inv)
        procurement.validate_invoice(owner, inv)
        return inv

    first = buy("15000", "800")
    assert first.lines[0].total_qty == 250 and first.documents
    assert onion.direct_price == 800 and not onion.is_generic
    buy("17500", "900")  # même produit, nouveau prix : deuxième lot gardé à part
    assert [l.direct_price for l, _ in inventory.lots_in_stock(onion.id)] == [800, 900]
    assert onion.direct_price == 800  # le plus ancien stock d'abord
    tr = inventory.ship(gerant, world["central"], world["point_loc"], [(onion, "260")])
    inventory.receive(world["pm"], tr)
    sale, _ = sales.point_sale(world["pm"], world["point"].id, [(onion.id, "255")])
    # 250 kg du 1er lot à 800 + 5 kg du 2e lot à 900 ; coût : 250 × 600 + 5 × 700
    assert sale.subtotal == 250 * 800 + 5 * 900
    assert sale.cost_total == 250 * 600 + 5 * 700
    assert [l.lot_ref for l, _ in inventory.lots_in_stock(onion.id)] == [Session.scalars(
        select(Lot.lot_ref).where(Lot.product_id == onion.id).order_by(Lot.received_at.desc())).first()]
    assert onion.direct_price == 900  # 1er lot épuisé : le prix courant passe au lot suivant
