"""Facturation intelligente : décomposition des lots en unités de base.

Implémente readme_md.md §5 :

    prix unitaire = prix total du lot / (nombre de colis × contenu par colis)

Le calcul est pur et arrondi au franc supérieur pour ne jamais vendre à perte.
"""

from __future__ import annotations

from math import ceil
from typing import Optional

UNITES_BASE = ("kg", "litre", "sachet", "pièce", "carton", "sac")


def quantite_totale_base(nombre_colis: int, contenu_par_colis: float) -> float:
    """Quantité totale en unité de base (kg, litres, sachets, pièces…)."""
    if nombre_colis <= 0 or contenu_par_colis <= 0:
        raise ValueError("Le nombre de colis et le contenu doivent être positifs.")
    return float(nombre_colis) * float(contenu_par_colis)


def prix_unitaire_base(cout_total: int, nombre_colis: int,
                       contenu_par_colis: float) -> int:
    """Prix d'une unité de base, arrondi au franc supérieur."""
    quantite = quantite_totale_base(nombre_colis, contenu_par_colis)
    if cout_total < 0:
        raise ValueError("Le coût total ne peut pas être négatif.")
    return int(ceil(int(cout_total) / quantite))


def decomposer_lot(cout_total: int, nombre_colis: int, contenu_par_colis: float,
                   unite_base: str = "kg",
                   marge_pct: float = 0.0,
                   prix_vente_force: Optional[int] = None) -> dict:
    """Calcule la décomposition complète d'un lot fournisseur.

    Retourne un dictionnaire prêt à être enregistré dans une ligne de facture.
    """
    if unite_base not in UNITES_BASE:
        unite_base = "pièce"

    quantite = quantite_totale_base(nombre_colis, contenu_par_colis)
    prix_achat = prix_unitaire_base(cout_total, nombre_colis, contenu_par_colis)

    if prix_vente_force is not None:
        prix_vente = max(0, int(prix_vente_force))
    else:
        prix_vente = int(ceil(prix_achat * (1 + max(0.0, marge_pct) / 100.0)))

    return {
        "quantite_base": quantite,
        "prix_unitaire_achat": prix_achat,
        "prix_unitaire_vente": prix_vente,
        "unite_base": unite_base,
        "marge_pct": marge_pct,
        "cout_total": int(cout_total),
    }


def valeur_stock_ligne(quantite_base: float, prix_unitaire_achat: int) -> int:
    """Valorisation d'une quantité en stock au prix d'achat unitaire."""
    return int(round(float(quantite_base) * int(prix_unitaire_achat)))
