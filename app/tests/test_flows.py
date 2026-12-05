"""Parcours complets : commandes, paiements, caisse, commerçants, crédit, GPU, gestion locale, comptabilité."""
import hashlib
import hmac
import json
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from ytioune.db import Session
from ytioune.models import Loan, OutboxEvent
from ytioune.services import (accounting_client, cash, credit, gpu, inventory, local, merchants, orders, payments,
                              sales)
from ytioune.utils import Conflict, DomainError, Forbidden, utcnow

from .conftest import make_user


def _stock_point(world, qty="100"):
    tr = inventory.ship(world["gerant"], world["central"], world["point_loc"], [(world["rice"], qty)])
    inventory.receive(world["pm"], tr)


def _acc(op="dashboard", **params):
    Session.commit()
    return accounting_client.call(op, params)


def test_full_order_lifecycle(app, world):
    c = world["client"]
    orders.add_to_cart(c, world["rice"].id, "10")
    order = orders.place_order(c, idempotency_key="k1")
    assert orders.place_order(c, idempotency_key="k1").id == order.id
    assert order.total == Decimal("4500.00") and order.status == "submitted"
    with pytest.raises(Forbidden):
        orders.review(world["pm2"], order, "approve")
    orders.review(world["pm"], order, "approve")
    assert inventory.available(world["central"].id, world["rice"].id) == Decimal("490")
    with pytest.raises(DomainError):
        orders.hand_over(world["pm"], order)  # pas avant paiement
    orders.start_preparation(world["gerant"], order)
    orders.ready_for_dispatch(world["gerant"], order)
    orders.dispatch(world["gerant"], order)
    orders.confirm_reception(world["pm"], order)
    assert order.status == "awaiting_payment"
    pay = payments.pay_order(world["pm"], order, "wave", transaction_ref="WAVE-1")
    assert pay.status == "under_review" and order.status == "awaiting_payment"
    with pytest.raises(Forbidden):
        payments.review(world["pm"], pay, True, "moi-même")  # le responsable de point ne valide pas
    payments.review(world["quartier"], pay, True, "Vu sur le relevé Wave")
    assert order.status == "ready_for_pickup"
    order, sale = orders.hand_over(world["pm"], order)
    assert order.status == "collected" and sale.payment_status == "paid" and sale.invoice.status == "paid"
    assert inventory.balance(world["point_loc"].id, world["rice"].id) == Decimal("0")
    assert inventory.rebuild_check() == []


def test_transaction_reference_cannot_be_reused(app, world):
    _stock_point(world)
    s1, _ = sales.point_sale(world["pm"], world["point"].id, [(world["rice"].id, "2")])
    payments.pay_sale(world["pm"], s1, "wave", transaction_ref="REF-1")
    s2, _ = sales.point_sale(world["pm"], world["point"].id, [(world["rice"].id, "2")])
    with pytest.raises(Conflict):
        payments.pay_sale(world["pm"], s2, "wave", transaction_ref="REF-1")


def test_point_sale_idempotent_and_stock_limited(app, world):
    with pytest.raises(DomainError):  # rien au point
        sales.point_sale(world["pm"], world["point"].id, [(world["rice"].id, "1")])
    _stock_point(world, "10")
    sale, created = sales.point_sale(world["pm"], world["point"].id, [(world["rice"].id, "3")], idempotency_key="v1")
    again, created2 = sales.point_sale(world["pm"], world["point"].id, [(world["rice"].id, "3")], idempotency_key="v1")
    assert created and not created2 and again.id == sale.id
    assert inventory.balance(world["point_loc"].id, world["rice"].id) == Decimal("7")
    with pytest.raises(DomainError):
        sales.point_sale(world["pm"], world["point"].id, [(world["rice"].id, "1")], discount="100")
    payments.pay_sale(world["pm"], sale, "cash")
    assert sale.payment_status == "paid"
    sales.cancel(world["quartier"], sale, "Erreur de saisie")
    assert inventory.balance(world["point_loc"].id, world["rice"].id) == Decimal("10")
    assert sale.amount_paid == 0


def test_webhook_signature_and_amount_check(app, world, client):
    _stock_point(world)
    sale, _ = sales.point_sale(world["pm"], world["point"].id, [(world["rice"].id, "2")])
    pay = payments.pay_sale(world["pm"], sale, "wave", transaction_ref="TX-9")
    Session.commit()
    body = json.dumps({"transaction_ref": "TX-9", "amount": "900", "status": "succeeded",
                       "account": "+221771112233"}).encode()
    assert client.post("/api/v1/webhooks/wave", data=body, headers={"X-Signature": "bad"}).status_code == 401
    sig = hmac.new(b"w" * 40, body, hashlib.sha256).hexdigest()
    resp = client.post("/api/v1/webhooks/wave", data=body, headers={"X-Signature": sig, "Content-Type": "application/json"})
    assert resp.status_code == 200 and resp.json["status"] == "confirmed"
    resp = client.post("/api/v1/webhooks/wave", data=body, headers={"X-Signature": sig, "Content-Type": "application/json"})
    assert resp.json["status"] == "confirmed"  # rejeu sans double effet
    Session.expire_all()
    assert Session.get(type(sale), sale.id).amount_paid == Decimal("900.00")
    assert Session.get(type(pay), pay.id).status == "confirmed"


def test_cash_remittance_with_discrepancy(app, world):
    _stock_point(world)
    sale, _ = sales.point_sale(world["pm"], world["point"].id, [(world["rice"].id, "10")])
    payments.pay_sale(world["pm"], sale, "cash")
    day = cash.local_today()
    cs = cash.submit(world["pm"], world["point"].id, day, {"declared_cash": "4500"})
    assert cs.expected["cash"] == "4500.00"
    with pytest.raises(DomainError):
        cash.confirm_receipt(world["pm"], cs.id, {"received_cash": "4500"})
    cs = cash.confirm_receipt(world["quartier"], cs.id, {"received_cash": "4000"})
    assert cs.status == "discrepancy" and cs.discrepancy == Decimal("500.00")
    cash.justify(world["owner"], cs.id, "Billet de 500 manquant, retenue convenue")
    assert cs.status == "closed"


def test_merchant_consignment_and_trust(app, world, monkeypatch):
    monkeypatch.setattr("ytioune.services.identity.mailer.send_email", lambda *a, **k: None)
    m = merchants.recruit(world["quartier"], {"quartier_id": world["qr"].id, "kind": "reseller",
                                              "business_name": "Boutique Kane", "email": "kane@test.local",
                                              "contact_point_id": world["point"].id, "regime": "consignment",
                                              "initial_amount": "20000", "payment_terms_days": "10"}, "http://x")
    with pytest.raises(DomainError):  # plafond 20 000 : 100 kg × 410 = 41 000
        merchants.allocate(world["quartier"], m, [(world["rice"].id, "100")])
    alloc = merchants.allocate(world["quartier"], m, [(world["rice"].id, "40")])
    assert alloc.value == Decimal("16400.00")
    user = m.user
    user.state = "active"
    merchants.accept_allocation(user, alloc)
    assert merchants.open_debt(m) == 0 and merchants.consigned_value(m) == Decimal("16400.00")
    merchants.declare(user, m, "sale", world["rice"].id, "10", unit_price="450", idempotency_key="d1")
    merchants.declare(user, m, "sale", world["rice"].id, "10", unit_price="450", idempotency_key="d1")
    assert merchants.open_debt(m) == Decimal("4100.00")
    with pytest.raises(DomainError):
        merchants.declare(user, m, "consumption", world["rice"].id, "1")  # réservé aux transformateurs
    pay = merchants.record_repayment(world["pm"], m, "4100", "cash")
    assert pay.status == "confirmed" and merchants.open_debt(m) == 0 and m.on_time_streak == 1
    with pytest.raises(DomainError):
        merchants.request_increase(user, m)


def test_merchant_credit_sale_regime_a(app, world, monkeypatch):
    monkeypatch.setattr("ytioune.services.identity.mailer.send_email", lambda *a, **k: None)
    m = merchants.recruit(world["quartier"], {"quartier_id": world["qr"].id, "kind": "transformer",
                                              "business_name": "Atelier", "email": "atelier@test.local",
                                              "regime": "credit_sale", "initial_amount": "100000",
                                              "payment_terms_days": "7"}, "http://x")
    with pytest.raises(DomainError):
        merchants.sign_contract(world["quartier"], m, {"regime": "credit_sale", "initial_amount": "2000000",
                                                       "payment_terms_days": "7"})  # > 1 000 000 transformateur
    alloc = merchants.allocate(world["quartier"], m, [(world["oil"].id, "20")])
    merchants.accept_allocation(world["quartier"], alloc)
    assert merchants.open_debt(m) == Decimal("24400.00")
    merchants.declare(world["quartier"], m, "consumption", world["oil"].id, "5")
    assert merchants.open_debt(m) == Decimal("24400.00")  # régime A : la consommation ne crée pas de dette


def test_credit_program_rules(app, world):
    c = world["client"]
    _stock_point(world)
    sale, _ = sales.point_sale(world["pm"], world["point"].id, [(world["rice"].id, "20")], customer_id=c.id)
    with pytest.raises(DomainError):  # 9 000 > plafond initial 5 000
        payments.pay_sale(world["pm"], sale, "credit")
    payments.pay_sale(world["pm"], sale, "credit", amount="5000")
    acc = credit.account_for(c)
    assert credit.available(acc) == 0
    loan = Session.scalar(select(Loan).where(Loan.account_id == acc.id))
    assert (loan.due_at - loan.granted_at).days == 45
    # Échéance dépassée : rouge, puis rétrogradation impossible sous 5 000 → blocage après une période
    stats = credit.run_delinquency(now=loan.due_at + timedelta(minutes=1))
    assert acc.status == "late" and stats["late"] == 1
    credit.run_delinquency(now=loan.due_at + timedelta(days=16))
    assert acc.status == "blocked" and acc.limit == Decimal("5000")
    credit.run_delinquency(now=loan.due_at + timedelta(days=16))  # rejouable
    assert acc.status == "blocked"


def test_credit_downgrade_and_regularization(app, world):
    c = world["client"]
    acc = credit.account_for(c)
    acc.limit = Decimal("50000")
    _stock_point(world)
    sale, _ = sales.point_sale(world["pm"], world["point"].id, [(world["rice"].id, "20")], customer_id=c.id)
    payments.pay_sale(world["pm"], sale, "credit")
    loan = Session.scalar(select(Loan).where(Loan.account_id == acc.id))
    credit.run_delinquency(now=loan.due_at + timedelta(days=31))
    assert acc.status == "late" and acc.limit == Decimal("40000")
    loan.due_at = utcnow() - timedelta(days=31)  # cohérence avec l'horloge réelle pour le remboursement
    credit.record_repayment(world["pm"], c, "9000", "cash", world["point"].id)
    assert acc.status == "ok" and acc.limit == Decimal("40000") and acc.on_time_streak == 0


def test_gpu_wallet_contribution_withdrawal_and_payment(app, world, client):
    c = world["client"]
    Session.commit()
    headers = {"Authorization": "Bearer " + "s" * 40}
    body = {"reference": "task-1", "user_id": c.id, "amount": "8000"}
    assert client.post("/api/v1/gpu/contributions", json=body).status_code == 401
    assert client.post("/api/v1/gpu/contributions", json=body, headers=headers).status_code == 201
    assert client.post("/api/v1/gpu/contributions", json=body, headers=headers).status_code == 200
    Session.expire_all()
    assert gpu.balance(c.id) == Decimal("8000.00")
    wd = gpu.request_withdrawal(c, "3000", "wave", "+221770000001")
    with pytest.raises(Forbidden):
        gpu.process_withdrawal(world["pm"], wd.id, "failed")
    gpu.process_withdrawal(world["owner"], wd.id, "failed", note="Numéro invalide")
    assert gpu.balance(c.id) == Decimal("8000.00")
    with pytest.raises(DomainError):
        gpu.request_withdrawal(c, "9000", "wave", "+221770000001")


def test_local_device_sync_is_idempotent(app, world, client):
    _stock_point(world, "20")
    dev, raw = local.register_device(world["pm"], "Tablette", world["point_loc"].id)
    Session.commit()
    headers = {"Authorization": f"Bearer {raw}"}
    snap = client.get("/api/v1/local/snapshot", headers=headers).json
    assert any(p["id"] == world["rice"].id and p["stock"] == "20.000" for p in snap["products"])
    ops = [{"key": "op1", "op": "sale", "items": [{"product": world["rice"].id, "quantity": "2"}],
            "payment": {"method": "cash"}},
           {"key": "op2", "op": "sale", "items": [{"product": world["rice"].id, "quantity": "999"}]},
           {"key": "op3", "op": "loss", "product": world["rice"].id, "quantity": "1", "reason": "sac percé"}]
    r1 = client.post("/api/v1/local/sync", json={"batch_key": "b1", "operations": ops}, headers=headers).json
    assert r1["applied"] == 2 and len(r1["rejected"]) == 1
    r2 = client.post("/api/v1/local/sync", json={"batch_key": "b2", "operations": ops}, headers=headers).json
    assert r2["applied"] == 2  # rejouées : clés d'opération identiques, aucun doublon
    Session.expire_all()
    assert inventory.balance(world["point_loc"].id, world["rice"].id) == Decimal("17")
    assert client.get("/api/v1/local/snapshot", headers={"Authorization": "Bearer faux"}).status_code == 403
    local.revoke_device(world["pm"], dev.id)
    Session.commit()
    assert client.get("/api/v1/local/snapshot", headers=headers).status_code == 403


def test_accounting_ledger_is_balanced_chained_and_idempotent(app, world):
    _stock_point(world)
    sale, _ = sales.point_sale(world["pm"], world["point"].id, [(world["rice"].id, "10")])
    payments.pay_sale(world["pm"], sale, "cash")
    d = _acc(start=cash.local_today().isoformat(), end=cash.local_today().isoformat())
    assert Decimal(d["revenue"]) == Decimal("4500.00")
    assert Decimal(d["cogs"]) == (Decimal("10") * world["rice"].avg_cost).quantize(Decimal("0.01"))
    assert Decimal(d["treasury"]["571"][1]) == Decimal("4500.00")
    assert Decimal(d["payables"]["401"]) == Decimal("295000.00")
    total_stock = Decimal(d["stock_total"])
    assert total_stock == (Decimal("295000.00") - Decimal(d["cogs"]))
    status = _acc("status")
    assert status["events"].get("error", 0) == 0
    assert _acc("integrity")["problems"] == []
    # Rejouer la consommation ne double rien
    from ytioune.accounting import consumer
    from ytioune.accounting.db import AccSession
    ev = Session.scalar(select(OutboxEvent).where(OutboxEvent.event_type == "sale.completed"))
    assert consumer.handle({"id": ev.id, "seq": ev.seq, "event_type": ev.event_type, "payload": ev.payload,
                            "occurred_at": ev.occurred_at}) == "duplicate"
    AccSession.remove()


def test_accounting_tamper_detection_and_reversal(app, world):
    _acc("status")
    from ytioune.accounting.db import AccSession
    from ytioune.accounting.models import Line
    line = AccSession.scalar(select(Line).limit(1))
    line.debit = line.debit + 1 if line.debit else line.debit
    line.credit = line.credit + 1 if not line.debit else line.credit
    AccSession.commit()
    AccSession.remove()
    assert _acc("integrity")["problems"]
    anomalies = _acc("anomalies")["anomalies"]
    assert any(a["kind"] == "integrity" for a in anomalies)


def test_accounting_scope_filters(app, world):
    from ytioune.services.accounting_client import scope_filters
    assert scope_filters(world["quartier"], {})["quartier_id"] == world["qr"].id
    with pytest.raises(DomainError):
        scope_filters(world["quartier"], {"point_id": world["point2"].id})
    assert scope_filters(world["accountant"], {"point_id": world["point2"].id}) == {"point_id": world["point2"].id}


def test_reseller_price_applies_at_point(app, world):
    _stock_point(world)
    rev = make_user("rev2@test.local", category="reseller")
    sale, _ = sales.point_sale(world["pm"], world["point"].id, [(world["rice"].id, "10")], customer_id=rev.id)
    assert sale.total == Decimal("4100.00") and sale.category == "reseller"
