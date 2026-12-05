"""Règles pures de comptabilité en partie double (README §16.5).

Aucune dépendance à Flask ni à la base. Le plan comptable est volontairement
compact mais couvre tous les événements financiers décrits par le README :

* achats / fournisseurs ;
* stocks ;
* ventes ;
* créances clients et commerçants ;
* trésorerie (caisse, banque, mobile money) ;
* caisse des points et remises ;
* charges, produits et écarts de caisse.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Tuple

# code -> (libellé, nature, sens normal)
# nature : actif / passif / capitaux / charge / produit
PLAN_COMPTABLE: Dict[str, Tuple[str, str, str]] = {
    "101": ("Capital", "capitaux", "credit"),
    "120": ("Résultat de l'exercice", "capitaux", "credit"),
    "211": ("Stocks de marchandises", "actif", "debit"),
    "401": ("Fournisseurs", "passif", "credit"),
    "411": ("Clients et commerçants - créances", "actif", "debit"),
    "421": ("Personnel - rémunérations dues", "passif", "credit"),
    "512": ("Banque", "actif", "debit"),
    "521": ("Caisse siège", "actif", "debit"),
    "531": ("Mobile money (Wave / Orange Money)", "actif", "debit"),
    "571": ("Caisse des points de vente", "actif", "debit"),
    "601": ("Achats de marchandises", "charge", "debit"),
    "603": ("Variation des stocks", "charge", "debit"),
    "658": ("Charges diverses et écarts de caisse", "charge", "debit"),
    "661": ("Charges de personnel", "charge", "debit"),
    "701": ("Ventes de marchandises", "produit", "credit"),
    "706": ("Prestations de services", "produit", "credit"),
    "758": ("Produits divers", "produit", "credit"),
    "781": ("Écarts de caisse positifs / reprises", "produit", "credit"),
}

NATURES = ("actif", "passif", "capitaux", "charge", "produit")
NATURES_DEBIT = ("actif", "charge")
NATURES_CREDIT = ("passif", "capitaux", "produit")


def libelle_compte(code: str) -> str:
    return PLAN_COMPTABLE.get(str(code), (str(code), "", ""))[0]


def nature_compte(code: str) -> str:
    return PLAN_COMPTABLE.get(str(code), ("", "actif", "debit"))[1]


def sens_compte(code: str) -> str:
    return PLAN_COMPTABLE.get(str(code), ("", "", "debit"))[2]


def comptes_par_nature(nature: str) -> List[Tuple[str, str]]:
    return [(code, data[0]) for code, data in PLAN_COMPTABLE.items()
            if data[1] == nature]


def valider_lignes(lignes: Iterable[dict]) -> Tuple[bool, str, int, int]:
    """Valide une écriture.

    Retourne ``(ok, message, total_debit, total_credit)``.
    Une écriture doit comporter au moins deux lignes, des comptes connus,
    des montants positifs et un équilibre débit = crédit strict.
    """
    lignes = list(lignes or [])
    if len(lignes) < 2:
        return False, "Une écriture comptable requiert au moins deux lignes", 0, 0

    total_debit = 0
    total_credit = 0
    for ligne in lignes:
        code = str(ligne.get("compte_code", "")).strip()
        if code not in PLAN_COMPTABLE:
            return False, f"Compte inconnu : {code or '(vide)'}", 0, 0
        try:
            debit = int(ligne.get("debit") or 0)
            credit = int(ligne.get("credit") or 0)
        except (TypeError, ValueError):
            return False, "Montants comptables invalides", 0, 0
        if debit < 0 or credit < 0:
            return False, "Les montants doivent être positifs", 0, 0
        if debit and credit:
            return False, "Une ligne ne peut être à la fois débit et crédit", 0, 0
        if not debit and not credit:
            return False, "Une ligne doit porter un débit ou un crédit", 0, 0
        total_debit += debit
        total_credit += credit

    if total_debit != total_credit:
        return (False,
                f"Écriture déséquilibrée : débit {total_debit} ≠ crédit {total_credit}",
                total_debit, total_credit)
    if total_debit == 0:
        return False, "Écriture nulle", 0, 0
    return True, "", total_debit, total_credit


def solde(sens: str, debit: int, credit: int) -> int:
    """Solde signé d'un compte selon son sens normal."""
    if sens == "debit":
        return int(debit) - int(credit)
    return int(credit) - int(debit)
