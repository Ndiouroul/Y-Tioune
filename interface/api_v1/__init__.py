"""API HTTP versionnée (README §24).

Contrats interservices minimaux, authentifiés par session ou par en-tête
``X-API-Token`` (variable d'environnement ``API_TOKEN``). Les réponses sont en
JSON et les écritures réutilisent la couche application, donc les mêmes règles
métier que l'interface.
"""

from __future__ import annotations

import os
from datetime import date, datetime
from functools import wraps

from flask import Blueprint, g, jsonify, request

from ..application import services
from ..domain.prets import get_palier_info
from ..domain.roles import ROLE_DASH, ROLE_LABELS
from ..infra.db import (
    Client,
    Commande,
    FactureFournisseur,
    Merchant,
    PaiementMobile,
    PointDeVente,
    Produit,
    Utilisateur,
    Vente,
)

bp = Blueprint("api_v1", __name__, url_prefix="/api/v1")


# --- Helpers ---------------------------------------------------------------

def _iso(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _data() -> dict:
    return request.get_json(silent=True) or request.form.to_dict() or {}


def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _utilisateur_api():
    token = os.getenv("API_TOKEN", "").strip()
    header = request.headers.get("X-API-Token", "").strip()
    if token and header == token:
        return (g.db.query(Utilisateur)
                .filter(Utilisateur.role == ROLE_DASH).first())
    return g.get("user")


def api_auth(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = _utilisateur_api()
        if user is None:
            return jsonify({"erreur": "authentification requise"}), 401
        g.api_user = user
        return fn(*args, **kwargs)
    return wrapper


def _resultat(result, code_ok=200):
    charge = {"ok": bool(result.ok), "message": result.message}
    if getattr(result, "erreur_code", ""):
        charge["code"] = result.erreur_code
    if getattr(result, "data", None):
        charge["data"] = result.data
    return jsonify(charge), (code_ok if result.ok else 400)


def _user_json(user: Utilisateur) -> dict:
    return {
        "id": user.id, "username": user.username, "role": user.role,
        "role_libelle": ROLE_LABELS.get(user.role, user.role),
        "nom": user.nom, "prenom": user.prenom, "email": user.email,
        "telephone": user.telephone, "actif": bool(user.actif),
        "etat_compte": services.etat_compte(user),
        "validation_statut": user.validation_statut,
    }


def _point_json(point: PointDeVente) -> dict:
    return {
        "id": point.id, "nom": point.nom, "adresse": point.adresse,
        "actif": bool(point.actif),
        "departement_id": point.departement_id,
        "commune_id": point.commune_id,
        "quartier_id": point.quartier_id,
        "compte_wave": getattr(point, "compte_wave", ""),
        "compte_orange_money": getattr(point, "compte_orange_money", ""),
    }


def _produit_json(produit: Produit) -> dict:
    return {
        "id": produit.id, "nom": produit.nom, "categorie": produit.categorie,
        "famille": produit.famille, "reference": produit.reference_interne,
        "code_qr": produit.code_qr, "code_barres": produit.code_barres,
        "unite_base": produit.unite_base, "stock_global": produit.stock_global,
        "prix": {
            "direct": produit.prix_pour_categorie("direct"),
            "transformateur": produit.prix_pour_categorie("transformateur"),
            "revendeur": produit.prix_pour_categorie("revendeur_direct"),
        },
    }


def _commande_json(commande: Commande) -> dict:
    return {
        "id": commande.id, "client_id": commande.client_id,
        "point_id": commande.point_id, "statut": commande.statut,
        "statut_libelle": services.statut_commande_libelle(commande.statut),
        "montant": commande.montant,
        "paiement_statut": commande.paiement_statut,
        "montant_paye": commande.montant_paye,
        "cree_le": _iso(commande.created_at),
        "lignes": [{
            "produit_id": ligne.produit_id, "quantite": ligne.quantite,
            "prix_unitaire": ligne.prix_unitaire, "montant": ligne.montant,
        } for ligne in commande.lignes],
    }


def _vente_json(vente: Vente) -> dict:
    return {
        "id": vente.id, "point_id": vente.point_id,
        "produit_id": vente.produit_id, "client_id": vente.client_id,
        "quantite": vente.quantite, "montant": vente.montant,
        "date": _iso(vente.date_vente),
    }


def _paiement_json(paiement: PaiementMobile) -> dict:
    return {
        "id": paiement.id, "reference": paiement.reference,
        "moyen": paiement.moyen, "telephone": paiement.telephone,
        "montant": paiement.montant, "statut": paiement.statut,
        "commande_id": paiement.commande_id, "vente_id": paiement.vente_id,
        "client_id": paiement.client_id, "point_id": paiement.point_id,
        "reference_externe": paiement.reference_externe,
        "date_initiation": _iso(paiement.date_initiation),
        "date_confirmation": _iso(paiement.date_confirmation),
    }


def _merchant_json(merchant: Merchant) -> dict:
    return {
        "id": merchant.id, "nom": merchant.nom,
        "type": merchant.type_commercant,
        "regime": merchant.regime,
        "statut": merchant.statut,
        "statut_validation": merchant.statut_validation,
        "point_id": merchant.point_id, "quartier_id": merchant.quartier_id,
        "dette": merchant.dette, "montant_regle": merchant.montant_regle,
        "plafond_credit": merchant.plafond_credit,
    }


# --- Santé ----------------------------------------------------------------

@bp.get("/health")
def health():
    return jsonify({"status": "ok", "version": "v1",
                    "service": "y-tioune-api"})


# --- Identité -------------------------------------------------------------

@bp.post("/accounts")
@api_auth
def creer_compte():
    data = _data()
    result = services.creer_utilisateur(
        g.db, role=data.get("role", ""), username=data.get("username", ""),
        password=data.get("password", ""), nom=data.get("nom", ""),
        prenom=data.get("prenom", ""), email=data.get("email", ""),
        telephone=data.get("telephone", ""), adresse=data.get("adresse", ""),
        point_id=_int(data.get("point_id")) or None,
        departement_id=_int(data.get("departement_id")) or None,
        commune_id=_int(data.get("commune_id")) or None,
        quartier_id=_int(data.get("quartier_id")) or None,
        acteur=g.api_user)
    return _resultat(result, 201)


@bp.post("/accounts/activate")
def activer_compte():
    data = _data()
    result = services.activer_compte(
        g.db, data.get("token", ""), data.get("password", ""),
        data.get("confirmation", ""), data.get("nom", ""),
        data.get("prenom", ""), data.get("telephone", ""),
        data.get("adresse", ""), data.get("username", ""),
        data.get("photo_profil", ""))
    return _resultat(result)


@bp.post("/accounts/<int:user_id>/disable")
@api_auth
def desactiver_compte(user_id: int):
    data = _data()
    result = services.changer_etat_compte(
        g.db, user_id, data.get("etat", "disabled"),
        data.get("motif", ""), g.api_user)
    return _resultat(result)


@bp.post("/phone-verifications")
@api_auth
def demander_verification():
    data = _data()
    result = services.demander_verification_telephone(
        g.db, _int(data.get("client_id")), data.get("telephone", ""), g.api_user)
    return _resultat(result, 201)


@bp.post("/phone-verifications/confirm")
@api_auth
def confirmer_verification():
    data = _data()
    result = services.verifier_telephone(
        g.db, _int(data.get("client_id")), data.get("code", ""), g.api_user)
    return _resultat(result)


# --- Organisation ---------------------------------------------------------

@bp.get("/distribution-points")
@api_auth
def lister_points_api():
    points = services.lister_points(g.db, g.api_user)
    return jsonify({"points": [_point_json(p) for p in points]})


@bp.post("/distribution-points")
@api_auth
def creer_point_api():
    data = _data()
    result = services.creer_point(
        g.db, nom=data.get("nom", ""), adresse=data.get("adresse", ""),
        responsable_id=_int(data.get("responsable_id")) or None,
        departement_id=_int(data.get("departement_id")) or None,
        commune_id=_int(data.get("commune_id")) or None,
        quartier_id=_int(data.get("quartier_id")) or None,
        acteur=g.api_user)
    return _resultat(result, 201)


@bp.get("/distribution-points/<int:point_id>")
@api_auth
def detail_point_api(point_id: int):
    point = g.db.get(PointDeVente, point_id)
    if point is None:
        return jsonify({"erreur": "point introuvable"}), 404
    charge = _point_json(point)
    charge["stock"] = [
        {"produit_id": ligne["produit"].id,
         "nom": ligne["produit"].nom, "quantite": ligne["quantite"]}
        for ligne in services.inventaire_point(g.db, point.id)
    ]
    return jsonify(charge)


@bp.post("/organizational-assignments")
@api_auth
def affectation_api():
    data = _data()
    result = services.affecter_autorite(
        g.db, data.get("niveau", ""), _int(data.get("zone_id")),
        _int(data.get("user_id")), g.api_user)
    return _resultat(result, 201)


# --- Produits -------------------------------------------------------------

@bp.get("/products")
@api_auth
def lister_produits_api():
    return jsonify({"products": [_produit_json(p)
                                 for p in services.lister_produits(g.db)]})


@bp.post("/products")
@api_auth
def creer_produit_api():
    data = _data()
    result = services.creer_produit(
        g.db, nom=data.get("nom", ""), categorie=data.get("categorie", "denrée"),
        fournisseur=data.get("fournisseur", ""),
        unite_base=data.get("unite_base", "pièce"),
        prix_achat=_int(data.get("prix_achat")),
        prix_vente=_int(data.get("prix_vente")),
        acteur=g.api_user)
    return _resultat(result, 201)


@bp.put("/products/<int:produit_id>/prices")
@api_auth
def modifier_prix_api(produit_id: int):
    data = _data()
    result = services.modifier_prix_produit(
        g.db, produit_id, data.get("categorie", "direct"),
        _int(data.get("prix") or data.get("nouveau_prix")),
        motif=data.get("motif", ""), acteur=g.api_user)
    return _resultat(result)


@bp.post("/products/<int:produit_id>/identifiers")
@api_auth
def identifiants_produit_api(produit_id: int):
    produit = g.db.get(Produit, produit_id)
    if produit is None:
        return jsonify({"erreur": "produit introuvable"}), 404
    data = _data()
    for champ in ("reference_interne", "code_qr", "code_barres", "famille"):
        if champ in data:
            setattr(produit, champ, str(data[champ] or ""))
    g.db.commit()
    return jsonify({"ok": True, "produit": _produit_json(produit)})


# --- Stock ----------------------------------------------------------------

@bp.get("/stock")
@api_auth
def stock_api():
    produits = services.lister_produits(g.db)
    return jsonify({"stock": [{
        "produit_id": p.id, "nom": p.nom,
        "stock_global": p.stock_global, "unite": p.unite_base,
        "valeur": p.valeur_stock,
    } for p in produits]})


@bp.post("/stock/transfers")
@api_auth
def transfert_stock_api():
    data = _data()
    result = services.approvisionner_point(
        g.db, _int(data.get("point_id")), _int(data.get("produit_id")),
        _int(data.get("quantite")), g.api_user)
    return _resultat(result, 201)


@bp.post("/stock/inventories")
@api_auth
def inventaire_stock_api():
    data = _data()
    comptages = data.get("comptages", {})
    if isinstance(comptages, list):
        comptages = {int(item["produit_id"]): int(item["quantite"])
                     for item in comptages}
    result = services.inventorier_point(
        g.db, _int(data.get("point_id")), comptages,
        data.get("commentaire", ""), g.api_user)
    return _resultat(result, 201)


@bp.post("/stock/adjustments")
@api_auth
def ajustement_stock_api():
    return inventaire_stock_api()


# --- Commandes ------------------------------------------------------------

@bp.get("/orders")
@api_auth
def lister_commandes_api():
    commandes = services.lister_commandes(g.db, g.api_user)
    return jsonify({"orders": [_commande_json(c) for c in commandes]})


@bp.post("/orders")
@api_auth
def creer_commande_api():
    data = _data()
    lignes = data.get("lignes") or data.get("lines") or []
    result = services.creer_commande(
        g.db, _int(data.get("client_id")), _int(data.get("point_id")),
        lignes, note=data.get("note", ""), acteur=g.api_user)
    return _resultat(result, 201)


@bp.get("/orders/<int:commande_id>")
@api_auth
def detail_commande_api(commande_id: int):
    commande = services.obtenir_commande(g.db, commande_id)
    if commande is None:
        return jsonify({"erreur": "commande introuvable"}), 404
    return jsonify(_commande_json(commande))


_ACTIONS_COMMANDE = {
    "approve": "validee",
    "prepare": "prete",
    "ready-for-dispatch": "prete",
    "receive-at-point": "prete",
    "collect": "retiree",
    "cancel": "annulee",
    "reject": "annulee",
}


@bp.post("/orders/<int:commande_id>/<action>")
@api_auth
def action_commande_api(commande_id: int, action: str):
    cible = _ACTIONS_COMMANDE.get(action)
    if cible is None:
        return jsonify({"erreur": "action inconnue"}), 400
    result = services.changer_statut_commande(g.db, commande_id, cible, g.api_user)
    return _resultat(result)


# --- Ventes ---------------------------------------------------------------

@bp.get("/sales")
@api_auth
def lister_ventes_api():
    ventes = services.lister_ventes(g.db, g.api_user)
    return jsonify({"sales": [_vente_json(v) for v in ventes]})


@bp.post("/sales")
@api_auth
def creer_vente_api():
    data = _data()
    result = services.enregistrer_vente(
        g.db, _int(data.get("point_id")), _int(data.get("produit_id")),
        _int(data.get("quantite")), _int(data.get("client_id")) or None,
        g.api_user)
    return _resultat(result, 201)


@bp.get("/sales/<int:vente_id>")
@api_auth
def detail_vente_api(vente_id: int):
    vente = g.db.get(Vente, vente_id)
    if vente is None:
        return jsonify({"erreur": "vente introuvable"}), 404
    return jsonify(_vente_json(vente))


@bp.post("/sales/<int:vente_id>/validate")
@api_auth
def valider_vente_api(vente_id: int):
    vente = g.db.get(Vente, vente_id)
    if vente is None:
        return jsonify({"erreur": "vente introuvable"}), 404
    return jsonify({"ok": True, "sale": _vente_json(vente)})


@bp.get("/sales/<int:vente_id>/invoice")
@api_auth
def facture_vente_api(vente_id: int):
    vente = g.db.get(Vente, vente_id)
    if vente is None:
        return jsonify({"erreur": "vente introuvable"}), 404
    return jsonify({
        "numero": f"FV-{vente.id}", "date": _iso(vente.date_vente),
        "client_id": vente.client_id, "point_id": vente.point_id,
        "lignes": [_vente_json(vente)], "total": vente.montant,
    })


# --- Paiements ------------------------------------------------------------

@bp.get("/payments")
@api_auth
def lister_paiements_api():
    paiements = services.lister_paiements(
        g.db, g.api_user, statut=request.args.get("statut") or None)
    return jsonify({"payments": [_paiement_json(p) for p in paiements]})


@bp.post("/payments")
@api_auth
def initier_paiement_api():
    data = _data()
    result = services.initier_paiement(
        g.db, montant=_int(data.get("montant")),
        moyen=data.get("moyen", "wave"),
        telephone=data.get("telephone", ""),
        point_id=_int(data.get("point_id")) or None,
        commande_id=_int(data.get("commande_id")) or None,
        vente_id=_int(data.get("vente_id")) or None,
        client_id=_int(data.get("client_id")) or None,
        acteur=g.api_user,
        idempotence_key=request.headers.get("Idempotency-Key", "") or
        data.get("idempotence_key", ""),
        note=data.get("note", ""))
    return _resultat(result, 201)


@bp.get("/payments/<int:paiement_id>")
@api_auth
def detail_paiement_api(paiement_id: int):
    paiement = g.db.get(PaiementMobile, paiement_id)
    if paiement is None:
        return jsonify({"erreur": "paiement introuvable"}), 404
    return jsonify(_paiement_json(paiement))


@bp.post("/payments/<int:paiement_id>/confirm")
@api_auth
def confirmer_paiement_api(paiement_id: int):
    data = _data()
    result = services.confirmer_paiement(
        g.db, paiement_id, data.get("reference_externe", ""), g.api_user)
    return _resultat(result)


@bp.post("/payments/<int:paiement_id>/refund")
@api_auth
def rembourser_paiement_api(paiement_id: int):
    data = _data()
    result = services.rembourser_paiement(
        g.db, paiement_id, data.get("motif", ""), g.api_user)
    return _resultat(result)


# --- Commerçants ----------------------------------------------------------

@bp.get("/merchants")
@api_auth
def lister_merchants_api():
    merchants = services.lister_merchants(g.db, g.api_user)
    return jsonify({"merchants": [_merchant_json(m) for m in merchants]})


@bp.post("/merchants")
@api_auth
def creer_merchant_api():
    data = _data()
    result = services.creer_merchant(
        g.db, nom=data.get("nom", ""),
        type_commercant=data.get("type_commercant", "revendeur_direct"),
        contact=data.get("contact", ""),
        telephone=data.get("telephone", ""),
        adresse=data.get("adresse", ""),
        point_id=_int(data.get("point_id")) or None,
        plafond_credit=_int(data.get("plafond_credit")),
        acteur=g.api_user, regime=data.get("regime", "credit"),
        quartier_id=_int(data.get("quartier_id")) or None)
    return _resultat(result, 201)


@bp.post("/merchants/<int:merchant_id>/allocation-requests")
@api_auth
def demande_allocation_api(merchant_id: int):
    data = _data()
    result = services.creer_contrat_commercant(
        g.db, merchant_id, regime=data.get("regime", "credit"),
        valeur_initiale=_int(data.get("valeur_initiale")),
        conditions=data.get("conditions", ""), acteur=g.api_user,
        statut="brouillon")
    return _resultat(result, 202)


@bp.post("/merchants/<int:merchant_id>/allocations")
@api_auth
def allocation_merchant_api(merchant_id: int):
    data = _data()
    result = services.allouer_marchandise(
        g.db, merchant_id, _int(data.get("produit_id")),
        _int(data.get("quantite")),
        contrat_id=_int(data.get("contrat_id")) or None,
        valeur_unitaire=_int(data.get("valeur_unitaire")) or None,
        acteur=g.api_user)
    return _resultat(result, 201)


@bp.post("/merchants/<int:merchant_id>/inventories")
@api_auth
def inventaire_merchant_api(merchant_id: int):
    data = _data()
    comptages = data.get("comptages", {})
    if isinstance(comptages, list):
        comptages = {int(item["mise_id"]): int(item["quantite"])
                     for item in comptages}
    else:
        comptages = {int(k): int(v) for k, v in comptages.items()}
    result = services.inventaire_commercant(
        g.db, merchant_id, comptages, data.get("commentaire", ""), g.api_user)
    return _resultat(result, 201)


@bp.get("/merchants/<int:merchant_id>/account")
@api_auth
def compte_merchant_api(merchant_id: int):
    compte = services.compte_commercant(g.db, merchant_id)
    if not compte:
        return jsonify({"erreur": "commerçant introuvable"}), 404
    merchant = compte["merchant"]
    return jsonify({
        "merchant": _merchant_json(merchant),
        "recu": compte["recu"], "vendu": compte["vendu"],
        "consomme": compte["consomme"], "restant": compte["restant"],
        "valeur_allouee": compte["valeur_allouee"],
        "dette": compte["dette"], "regle": compte["regle"],
    })


# --- Comptabilité ---------------------------------------------------------

@bp.get("/accounting/dashboard")
@api_auth
def comptabilite_dashboard_api():
    resume = services.resume_comptabilite(g.db)
    resume.pop("balance", None)
    return jsonify(resume)


@bp.get("/accounting/stock-valuation")
@api_auth
def comptabilite_stock_api():
    return jsonify({"valeur_stock": services.valeur_stock(g.db)})


@bp.get("/accounting/cash-position")
@api_auth
def comptabilite_tresorerie_api():
    return jsonify({"liquidites": int(services.get_compte(g.db).liquidites)})


@bp.get("/accounting/receivables")
@api_auth
def comptabilite_creances_api():
    prets = services.prets_en_cours_montant(g.db)
    merchants = g.db.query(Merchant).all()
    return jsonify({
        "prets": prets,
        "commercants": sum(int(m.dette or 0) for m in merchants),
        "total": prets + sum(int(m.dette or 0) for m in merchants),
    })


@bp.get("/accounting/payables")
@api_auth
def comptabilite_dettes_api():
    factures = g.db.query(FactureFournisseur).all()
    return jsonify({"fournisseurs": sum(int(f.montant_total or 0) for f in factures)})


@bp.get("/accounting/results")
@api_auth
def comptabilite_resultat_api():
    balance = services.balance_comptable(g.db)
    return jsonify({
        "produits": balance["totaux_nature"]["produit"],
        "charges": balance["totaux_nature"]["charge"],
        "resultat": balance["resultat"],
        "equilibre": balance["equilibre"],
    })


@bp.get("/accounting/journal")
@api_auth
def comptabilite_journal_api():
    compte = request.args.get("compte") or None
    return jsonify({"journal": services.grand_livre(g.db, compte)})
