"""Y-GPU dans Y-Thioune : analyse IA (produits, factures d'achat, contrats) et assistant conversationnel."""
from .conftest import login
from ytioune.db import Session
from ytioune.models import AssistantMessage
from ytioune.socle import medialink, ygpu_client


def _ygpu(app):
    app.config.update(YGPU_ENABLED=True, YGPU_BASE_URL="http://ygpu.test/api/v1", YGPU_API_KEY="k" * 40,
                      YGPU_MEDIA_BASE_URL="http://y-tioune:8000")


def test_ai_reviews_products_and_invoices(app, world, monkeypatch):
    from ytioune.services import ai_review
    rice, inv = world["rice"], world["invoice"]
    rice.image = "products/x/riz.png"
    inv.documents = ["invoices/x/facture.pdf"]
    Session.commit()
    _ygpu(app)
    sent = []
    monkeypatch.setattr(ygpu_client, "validate", lambda p: sent.append(p) or
                        {"analysis_status": "PENDING", "request_id": p["request_id"]})
    assert ai_review.run() == 2
    Session.commit()
    tasks = {p["entity"]["type"]: p["context"]["task"] for p in sent}
    assert tasks == {"product": "coherence", "purchase_invoice": "document"}
    url = next(p for p in sent if p["entity"]["type"] == "purchase_invoice")["entity"]["images"][0]["url"]
    key, q = url.split("/media/t/")[1].split("?")
    exp, sig = q.replace("exp=", "").split("&sig=")
    assert medialink.check(app.config["SECRET_KEY"], key, exp, sig)
    monkeypatch.setattr(ygpu_client, "validation_status", lambda rid: {
        "analysis_status": "COMPLETED", "coherence": "COHERENT", "findings": [], "confidence": 0.9})
    ai_review.run()
    Session.commit()
    Session.refresh(rice)
    assert rice.ai_review["state"] == "done"
    from ytioune.services import catalog
    catalog.update_product(world["gerant"], rice, {"name": "Riz brisé parfumé", "description": "", "available": "1"})
    assert rice.ai_review == {}  # fiche modifiée : nouvelle analyse


def test_signed_media_serves_private_files_only_with_signature(app):
    from ytioune.services import storage
    storage.put_bytes("invoices/x/f.pdf", b"%PDF-1.4 test", "application/pdf")
    client = app.test_client()
    url = medialink.url("", "/media/t", app.config["SECRET_KEY"], "invoices/x/f.pdf", 60)
    assert client.get(url).data == b"%PDF-1.4 test"
    assert client.get(url.replace("sig=", "sig=0")).status_code == 404
    assert client.get("/media/invoices/x/f.pdf").status_code == 404


def test_assistant_local_then_ygpu(app, world, monkeypatch):
    from ytioune.services import assistant
    c = world["client"]
    msg = assistant.ask(c, "Quel est le prix du riz ?")
    assert msg.engine == "local" and "Riz brisé" in msg.content and "450" in msg.content
    _ygpu(app)
    seen = {}

    def converse(cid, message, history=None, context=None, **kw):
        seen.update(cid=cid, history=history, context=context)
        return {"reply": "Le riz brisé est à 450 FCFA le kg."}
    monkeypatch.setattr(ygpu_client, "converse", converse)
    msg = assistant.ask(c, "Et l'huile ?")
    assert msg.engine == "ygpu" and seen["cid"] == f"etune-{c.id}"
    assert len(seen["history"]) == 2 and any(f["produit"] == "Huile vrac" for f in seen["context"]["catalogue"])
    assert not any("email" in str(f) for f in seen["context"]["catalogue"])


def test_assistant_page(app, world, client):
    login(client, "client@test.local")
    r = client.post("/compte/assistant", data={"message": "huile"})
    assert r.status_code in (302, 303)
    page = client.get("/compte/assistant")
    assert page.status_code == 200 and "Huile vrac".encode() in page.data
    assert Session.query(AssistantMessage).count() == 2
