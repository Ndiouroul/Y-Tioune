"""Règles pures de la hiérarchie territoriale et des commandes.

Aucune dépendance à Flask ni à la base : ces fonctions sont testables seules.
"""

from __future__ import annotations

from typing import Iterable, List, Optional, Sequence

# --- Hiérarchie territoriale (readme_md.md §1 et §3) ----------------------

NIVEAUX_TERRITORIAUX = ("departement", "commune", "quartier", "point")

ORDRE_HIERARCHIQUE = (
    "dash",
    "super_admin",
    "gerant_departement",
    "responsable_commune",
    "responsable_quartier",
    "agent",
)


def valider_arborescence(departement_id: Optional[int],
                         commune_id: Optional[int],
                         quartier_id: Optional[int]) -> Optional[str]:
    """Vérifie la cohérence d'un rattachement territorial.

    Retourne un message d'erreur ou ``None`` si le rattachement est acceptable.
    Les identifiants fournis doivent former une chaîne continue
    département → commune → quartier.
    """
    if commune_id and not departement_id:
        return "Une commune doit être rattachée à un département."
    if quartier_id and not commune_id:
        return "Un quartier doit être rattaché à une commune."
    return None


def perimetre(role: str, utilisateur) -> dict:
    """Décrit le périmètre de données visible par un utilisateur.

    Retourne un dictionnaire de filtres (identifiants ou ``None`` = global).
    """
    role = role or ""
    if role in ("dash", "super_admin", "admin", "rh"):
        return {}
    if role == "gerant_departement":
        return {"departement_id": getattr(utilisateur, "departement_id", None)}
    if role == "responsable_commune":
        return {"commune_id": getattr(utilisateur, "commune_id", None)}
    if role in ("responsable_quartier", "agent"):
        return {"quartier_id": getattr(utilisateur, "quartier_id", None)}
    if role == "responsable":
        return {"point_id": getattr(utilisateur, "point_id", None)}
    return {"utilisateur_id": getattr(utilisateur, "id", None)}


# --- Commandes (readme_md.md §4.A) ----------------------------------------

STATUTS_COMMANDE = (
    "en_attente",      # créée par le client / l'agent
    "validee",         # acceptée par la responsable de commune
    "prete",           # déstockée et acheminée au point de retrait
    "retiree",         # retirée et confirmée par le client
    "annulee",         # annulée avant retrait
)

TRANSITIONS_COMMANDE = {
    "en_attente": ("validee", "annulee"),
    "validee": ("prete", "annulee"),
    "prete": ("retiree",),
    "retiree": (),
    "annulee": (),
}


def transition_autorisee(statut_actuel: str, statut_cible: str) -> bool:
    return statut_cible in TRANSITIONS_COMMANDE.get(statut_actuel, ())


def statut_commande_libelle(statut: str) -> str:
    return {
        "en_attente": "En attente",
        "validee": "Validée",
        "prete": "Prête au retrait",
        "retiree": "Retirée",
        "annulee": "Annulée",
    }.get(statut, statut)


def total_commande(lignes: Iterable) -> int:
    """Somme des montants de lignes (``quantite * prix_unitaire``)."""
    total = 0
    for ligne in lignes:
        quantite = getattr(ligne, "quantite", 0) or 0
        prix = getattr(ligne, "prix_unitaire", 0) or 0
        total += int(quantite) * int(prix)
    return total


def verifier_disponibilites(demandes: Sequence[dict],
                            stocks: dict) -> List[str]:
    """Retourne la liste des produits manquants.

    ``demandes`` : [{"produit_id", "quantite", "nom"}] ;
    ``stocks``   : {produit_id: quantité disponible}.
    """
    erreurs = []
    for demande in demandes:
        produit_id = demande.get("produit_id")
        quantite = int(demande.get("quantite") or 0)
        disponible = int(stocks.get(produit_id, 0))
        if quantite <= 0:
            erreurs.append(f"Quantité invalide pour {demande.get('nom', produit_id)}")
        elif disponible < quantite:
            erreurs.append(
                f"{demande.get('nom', produit_id)} : {disponible} disponible(s), "
                f"{quantite} demandé(s)"
            )
    return erreurs
