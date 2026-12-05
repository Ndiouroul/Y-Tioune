"""Règles catalogue : catégories commerciales, tarifs et conversions.

Implémente README §4 (produits/variantes), §5 (unités et conversions) et
§7 (catégories commerciales et tarification).

Ce module est volontairement pur : il ne dépend pas de SQLAlchemy et peut être
testé isolément. La sélection du tarif est toujours faite par le serveur à
partir de la catégorie commerciale du compte, jamais par le client.
"""

from __future__ import annotations

from typing import Optional

from .facturation import quantite_totale_base

CATEGORIE_DIRECT = "direct"
CATEGORIE_TRANSFORMATEUR = "transformateur"
CATEGORIE_REVENDEUR = "revendeur_direct"

CATEGORIES_COMMERCIALES = {
    CATEGORIE_DIRECT: "Client direct",
    CATEGORIE_TRANSFORMATEUR: "Revendeur transformateur",
    CATEGORIE_REVENDEUR: "Revendeur direct",
}

CATEGORIE_ALIASES = {
    "client_direct": CATEGORIE_DIRECT,
    "client": CATEGORIE_DIRECT,
    "particulier": CATEGORIE_DIRECT,
    "revendeur_transformateur": CATEGORIE_TRANSFORMATEUR,
    "transformateur": CATEGORIE_TRANSFORMATEUR,
    "restaurant": CATEGORIE_TRANSFORMATEUR,
    "revendeur": CATEGORIE_REVENDEUR,
    "revendeur_direct": CATEGORIE_REVENDEUR,
    "boutique": CATEGORIE_REVENDEUR,
}

UNITES_MASSE = {"kg", "g", "tonne", "t"}
UNITES_VOLUME = {"litre", "l", "ml", "cl"}


def normaliser_categorie(categorie: Optional[str]) -> str:
    """Ramène une catégorie commerciale à l'une des trois valeurs canoniques."""
    valeur = (categorie or "").strip().lower()
    return CATEGORIE_ALIASES.get(valeur, valeur if valeur in CATEGORIES_COMMERCIALES else CATEGORIE_DIRECT)


def libelle_categorie(categorie: Optional[str]) -> str:
    return CATEGORIES_COMMERCIALES.get(normaliser_categorie(categorie), "Client direct")


def prix_pour_categorie(produit, categorie: Optional[str]) -> int:
    """Retourne le prix de vente applicable au produit pour la catégorie donnée.

    ``produit`` est un objet exposant les attributs de prix (model Produit) ; on
    reste tolérant aux anciens enregistrements qui n'ont que ``prix_vente``.
    """
    cat = normaliser_categorie(categorie)
    direct = int(getattr(produit, "prix_vente_direct", 0) or 0)
    transformateur = int(getattr(produit, "prix_vente_transformateur", 0) or 0)
    revendeur = int(getattr(produit, "prix_vente_revendeur", 0) or 0)
    legacy = int(getattr(produit, "prix_vente", 0) or 0)

    def _positif(*valeurs: int) -> int:
        for v in valeurs:
            if v and v > 0:
                return v
        return 0

    if cat == CATEGORIE_TRANSFORMATEUR:
        return _positif(transformateur, direct, legacy)
    if cat == CATEGORIE_REVENDEUR:
        return _positif(revendeur, direct, legacy)
    return _positif(direct, legacy)


def normaliser_unite(unite: Optional[str]) -> str:
    valeur = (unite or "").strip().lower()
    table = {
        "kilogramme": "kg", "kilo": "kg", "kgs": "kg",
        "litres": "litre", "l": "litre", "lt": "litre",
        "pièces": "pièce", "piece": "pièce", "pieces": "pièce", "unité": "pièce",
        "sacs": "sac", "cartons": "carton", "sachets": "sachet",
    }
    return table.get(valeur, valeur or "pièce")


def conversion_compatible(source: str, destination: str) -> bool:
    """Vérifie que deux unités appartiennent à la même famille dimensionnelle.

    README §5.3 : ne jamais supposer une conversion masse <-> volume sans
    règle de densité explicite.
    """
    src = normaliser_unite(source)
    dst = normaliser_unite(destination)
    if src == dst:
        return True
    if src in UNITES_MASSE and dst in UNITES_MASSE:
        return True
    if src in UNITES_VOLUME and dst in UNITES_VOLUME:
        return True
    return False


def quantite_normalisee(nombre_colis: int, contenu_par_colis: float,
                        unite_source: Optional[str] = None,
                        unite_stock: Optional[str] = None) -> float:
    """Quantité exprimée dans l'unité de stock de référence.

    Une conversion explicite (facteur par conditionnement) est portée par
    ``contenu_par_colis``. On refuse les conversions masse/volume incohérentes.
    """
    if unite_source and unite_stock and not conversion_compatible(unite_source, unite_stock):
        raise ValueError(
            f"Conversion impossible de {unite_source!r} vers {unite_stock!r} "
            "sans règle explicite.")
    return quantite_totale_base(nombre_colis, contenu_par_colis)
