"""Rendu des pages, droits d'accès et en-têtes de sécurité."""
import pytest

from ytioune.db import Session
from ytioune.services import merchants

from .conftest import login


def test_security_headers_and_public_pages(client, world):
    resp = client.get("/")
    assert resp.status_code == 200
    csp = resp.headers["Content-Security-Policy"]
    assert "script-src 'self'" in csp and "unsafe-inline" not in csp.split("script-src")[1].split(";")[0]
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert client.get(f"/p/{world['rice'].qr_token}").status_code == 200
    assert client.get(f"/p/{world['rice'].qr_token}/qr.svg").mimetype == "image/svg+xml"
    assert client.get("/scanner?code=" + world["rice"].sku).status_code == 302
    assert client.get("/connexion").status_code == 200
    assert client.get("/inscription").status_code == 404  # pas d'inscription libre


def test_login_rate_limit_counts_failures_only(client, world):
    for _ in range(10):
        login(client, "point@test.local", "mauvais")
    assert login(client, "point@test.local").status_code == 429


@pytest.mark.parametrize("path", [
    "/gestion/", "/gestion/organisation", "/gestion/acteurs", "/gestion/catalogue", "/gestion/achats",
    "/gestion/avances", "/gestion/stocks", "/gestion/commandes", "/gestion/ventes", "/gestion/paiements",
    "/gestion/caisse", "/gestion/depenses", "/gestion/commercants", "/gestion/credit", "/gestion/comptabilite",
    "/gestion/comptabilite/journal", "/gestion/comptabilite/controles", "/gestion/audit", "/gestion/appareils",
    "/gestion/retraits-gpu", "/gestion/scan", "/compte/", "/compte/profil", "/compte/catalogue", "/compte/panier",
    "/compte/commandes", "/compte/achats", "/compte/credit", "/compte/gpu", "/compte/notifications",
])
def test_owner_pages_render(client, world, path):
    login(client, "direction@test.local")
    resp = client.get(path)
    assert resp.status_code == 200, path


def test_detail_pages_render(client, world):
    login(client, "direction@test.local")
    for path in (f"/gestion/catalogue/{world['rice'].id}", f"/gestion/catalogue/{world['rice'].id}/etiquette",
                 f"/gestion/achats/{world['invoice'].id}", f"/gestion/stocks/{world['central'].id}",
                 f"/gestion/points/{world['point'].id}", f"/gestion/vente/{world['point'].id}",
                 f"/gestion/caisse/point/{world['point'].id}", f"/gestion/acteurs/{world['pm'].id}"):
        assert client.get(path).status_code == 200, path


def test_point_manager_scope_enforced(client, world):
    login(client, "point@test.local")
    assert client.get(f"/gestion/vente/{world['point'].id}").status_code == 200
    assert client.get(f"/gestion/vente/{world['point2'].id}").status_code == 403
    assert client.get("/gestion/audit").status_code == 403
    assert client.get("/gestion/achats").status_code == 403


def test_customer_cannot_access_staff(client, world):
    login(client, "client@test.local")
    assert client.get("/compte/").status_code == 200
    assert client.get("/gestion/").status_code == 403
    assert client.get("/commerce/").status_code == 403


def test_customer_order_via_pages(client, world):
    login(client, "client@test.local")
    client.post("/compte/panier", data={"action": "add", "product_id": world["rice"].id, "quantity": "3"})
    resp = client.post("/compte/panier", data={"action": "order", "idempotency_key": "abc"})
    assert resp.status_code == 302 and "/compte/commandes/" in resp.headers["Location"]
    assert client.get(resp.headers["Location"]).status_code == 200


def test_merchant_space(client, world, monkeypatch):
    monkeypatch.setattr("ytioune.services.identity.mailer.send_email", lambda *a, **k: None)
    from .conftest import make_user
    make_user("marchand@test.local", category="reseller")
    m = merchants.recruit(world["quartier"], {"quartier_id": world["qr"].id, "kind": "reseller",
                                              "business_name": "Chez Kane", "email": "marchand@test.local",
                                              "regime": "consignment", "initial_amount": "50000",
                                              "payment_terms_days": "10"}, "http://x")
    alloc = merchants.allocate(world["quartier"], m, [(world["rice"].id, "10")])
    Session.commit()
    login(client, "marchand@test.local")
    assert client.get("/commerce/").status_code == 200
    assert client.get(f"/commerce/mises-a-disposition/{alloc.id}").status_code == 200
    assert client.post(f"/commerce/mises-a-disposition/{alloc.id}").status_code == 302
    client.post("/deconnexion")
    login(client, "direction@test.local")
    assert client.get(f"/gestion/commercants/{m.id}").status_code == 200


def test_private_files_not_public(client, world):
    assert client.get("/media/private/proof/x.png").status_code == 404
    login(client, "client@test.local")
    assert client.get("/gestion/fichier/private/proof/x.png").status_code == 403


def test_private_proof_scoped_to_point(client, world):
    from ytioune.services import inventory, payments, sales, storage
    tr = inventory.ship(world["gerant"], world["central"], world["point_loc"], [(world["rice"], "10")])
    inventory.receive(world["pm"], tr)
    sale, _ = sales.point_sale(world["pm"], world["point"].id, [(world["rice"].id, "2")])
    key = storage.put_bytes("private/proof/test.png", b"\x89PNG\r\n\x1a\n" + b"0" * 20)
    payments.pay_sale(world["pm"], sale, "wave", transaction_ref="TX-P", proof=key)
    Session.commit()
    login(client, "point2@test.local")
    assert client.get(f"/gestion/fichier/{key}").status_code == 403  # autre point
    client.post("/deconnexion")
    login(client, "quartier@test.local")
    assert client.get(f"/gestion/fichier/{key}").status_code == 200


def test_visitor_routing_new_vs_returning(client, world):
    first = client.get("/")
    assert first.status_code == 200 and "Comment ça marche" in first.get_data(as_text=True)
    assert "yt_visited=1" in first.headers.get("Set-Cookie", "") and "HttpOnly" in first.headers["Set-Cookie"]
    again = client.get("/")  # habitué non connecté : directement le catalogue
    assert again.status_code == 302 and again.headers["Location"].endswith("/catalogue")
    page = client.get("/catalogue?q=riz")
    assert page.status_code == 200 and "Riz brisé" in page.get_data(as_text=True)
    assert client.get("/decouvrir").status_code == 200  # la présentation reste accessible
    login(client, "client@test.local")
    resp = client.get("/")
    assert resp.status_code == 302 and resp.headers["Location"].endswith("/compte/catalogue")
    assert client.get("/catalogue").status_code == 302
