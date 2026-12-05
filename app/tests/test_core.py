"""Identité, organisation, catalogue, achats et stocks."""
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from ytioune.db import Session
from ytioune.models import ActivationToken, StockMovement, User
from ytioune.services import catalog, identity, inventory, organization, procurement
from ytioune.utils import DomainError, Forbidden

from .conftest import make_user


def test_owner_created_and_promoted_by_email_only(app):
    owner = Session.scalar(select(User).where(User.email == "direction@test.local"))
    assert owner.is_owner and owner.state == "active"
    other = make_user("intrus@test.local")
    other.pseudo = "direction2"
    identity.ensure_owner({**app.config, "OWNER_EMAIL": "direction@test.local"})
    assert not other.is_owner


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
    identity.complete_profile(user, {"first_name": "Nd", "last_name": "Fall", "phone": "+221770001122"})
    assert user.state == "active_incomplete"  # téléphone non vérifié
    _, code = identity.start_phone_verification(user)
    with pytest.raises(DomainError):
        identity.confirm_phone(user, "000000" if code != "000000" else "111111")
    identity.confirm_phone(user, code)
    assert user.state == "active" and user.phone_verified_at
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
        identity.authenticate("point@test.local", "motdepasse-test-2026")
    identity.change_account_state(world["quartier"], world["pm"], "active", "Retour")
    assert identity.authenticate("point@test.local", "motdepasse-test-2026").state == "active"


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
    assert inventory.balance(world["central"].id, world["rice"].id) == Decimal("500")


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
    assert value < 0 and inventory.balance(world["central"].id, world["rice"].id) == Decimal("498")
    assert inventory.rebuild_check() == []


def test_conditioning_rule(app, world):
    rule = catalog.add_conversion(world["owner"], world["oil"], world["bottle"], "20", "20")
    Session.flush()
    inventory.condition(world["gerant"], world["central"], rule, "2")
    assert inventory.balance(world["central"].id, world["oil"].id) == Decimal("60")
    assert inventory.balance(world["central"].id, world["bottle"].id) == Decimal("40")
    assert world["bottle"].avg_cost == world["oil"].avg_cost


def test_prices_history_and_server_side_category(app, world):
    catalog.set_prices(world["owner"], world["rice"], {"direct": "475"}, "Hausse")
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
