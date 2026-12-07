"""Analyse par l'IA (Y-GPU) des fiches et pièces de Y-Thioune (readme_cons §11, §19.12).

- **Produits** : cohérence nom / description / photo (tâche « coherence ») ;
- **Factures d'achat** : lecture des pièces jointes (fournisseur, numéro, date, montants) pour contrôle croisé
  avec la saisie (tâche « document ») ;
- **Contrats commerçants** : lecture du contrat signé (parties, régime, montant, signatures).

Y-GPU propose ; les responsables décident (rien n'est validé ni refusé automatiquement). Sans Y-GPU, rien ne
change. Les fichiers sont lus par lien signé temporaire (/media/t), jamais par accès au stockage.
"""
from sqlalchemy import select

from ..db import Session
from ..models import MerchantContract, Product, PurchaseInvoice
from ..socle import ai_review
from ..utils import new_id

FINAL = ("done", "refused", "disabled")
INVOICE_SCHEMA = {"fields": [
    {"name": "fournisseur", "type": "text", "required": True},
    {"name": "numero_facture", "type": "identifier", "required": False},
    {"name": "date_facture", "type": "date", "required": False},
    {"name": "montant_total", "type": "amount", "required": True},
]}
CONTRACT_SCHEMA = {"fields": [
    {"name": "nom_commercant", "type": "text", "required": True},
    {"name": "regime", "type": "text", "required": False},
    {"name": "montant", "type": "amount", "required": False},
    {"name": "date_signature", "type": "date", "required": False},
    {"name": "signatures_presentes", "type": "boolean", "required": True},
]}


def _product(p):
    def build():
        return ({"type": "product", "id": p.id, "version": 1, "texts": [p.name or "", p.description or ""],
                 "data": {"name": p.name, "description": p.description,
                          "family": p.family.name if getattr(p, "family", None) else ""},
                 "images": ai_review.media([p.image] if p.image and not p.image.startswith(("http", "/")) else [])},
                {"operation": "UPDATE", "task": "coherence", "domain": "commerce", "project": "y-thioune"})
    return build


def _invoice(inv):
    def build():
        return ({"type": "purchase_invoice", "id": inv.id, "version": 1,
                 "texts": [f"Facture d'achat {inv.number}"],
                 "data": {"declared_supplier": inv.supplier.name if getattr(inv, "supplier", None) else "",
                          "declared_total": str(inv.total)},
                 "images": ai_review.media(inv.documents or [])},
                {"operation": "CREATE", "task": "document", "document_type": "facture_achat", "domain": "commerce",
                 "schema": INVOICE_SCHEMA})
    return build


def _contract(c):
    def build():
        return ({"type": "merchant_contract", "id": c.id, "version": 1, "texts": ["Contrat commerçant signé"],
                 "data": {"declared_regime": c.regime, "declared_amount": str(c.initial_amount)},
                 "images": ai_review.media([c.document])},
                {"operation": "CREATE", "task": "document", "document_type": "contrat_commercant",
                 "domain": "commerce", "schema": CONTRACT_SCHEMA})
    return build


def _pending(model, has_file):
    rows = Session.scalars(select(model).order_by(model.created_at.desc()).limit(200)).all()
    return [r for r in rows if has_file(r) and (r.ai_review or {}).get("state") not in FINAL]


def run(limit=6):
    """Fait avancer les analyses en attente (appelé par le worker). Renvoie le nombre d'éléments traités."""
    done = 0
    work = [(r, _product(r)) for r in _pending(Product, lambda p: bool(p.image) and not p.archived)] + \
           [(r, _invoice(r)) for r in _pending(PurchaseInvoice, lambda i: bool(i.documents) and i.status != "cancelled")] + \
           [(r, _contract(r)) for r in _pending(MerchantContract, lambda c: bool(c.document))]
    for row, build in work[:limit]:
        row.ai_review = ai_review.advance(row.ai_review or {}, build, new_id("aiv_"))
        done += 1
    return done
