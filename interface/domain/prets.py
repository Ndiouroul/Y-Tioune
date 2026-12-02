"""
Domain layer — règles métier pures du système de prêts / paliers.

Aucune dépendance à Flask, à une base de données ou à un service externe.
Toutes les règles du README (section 6 principalement) sont implémentées ici,
sous forme de fonctions pures et testables.
"""

from __future__ import annotations

from datetime import date, timedelta
from enum import Enum
from typing import Any, Dict, Optional

# --- Constantes métier (README §6) -----------------------------------------

DELAI_JOURS = 15          # délai de remboursement
MARGE_JOURS = 3           # marge de tolérance (jours 16 à 18)
DELAI_MAX_JOURS = DELAI_JOURS + MARGE_JOURS  # 18
PLAFOND_ABSOLU = 150_000  # aucun prêt ne dépasse 150 000 F
PALIER_MAX = 5
PALIER_BLOQUE = -1

# Plafonds par palier (README §6.2)
PLAFONDS: Dict[int, int] = {
    -1: 0,
    0: 15_000,
    1: 30_000,
    2: 50_000,
    3: 75_000,
    4: 100_000,
    5: 150_000,
}


class ServiceResult:
    """Résultat standardisé d'un cas d'usage : succès ou échec avec message."""

    def __init__(self, ok: bool, message: str = "",
                 data: Optional[Dict[str, Any]] = None,
                 erreur_code: Optional[str] = None):
        self.ok = ok
        self.message = message
        self.data = data or {}
        self.erreur_code = erreur_code

    def __bool__(self):
        return self.ok

    def __repr__(self):
        return f"ServiceResult(ok={self.ok}, code={self.erreur_code})"


class Palier(Enum):
    """Paliers de crédit et leurs plafonds."""

    NEG_UN = -1   # Client bloqué, aucun prêt
    ZERO = 0      # Palier de départ, plafond 15 000 F
    UN = 1        # Plafond 30 000 F
    DEUX = 2      # Plafond 50 000 F
    TROIS = 3     # Plafond 75 000 F
    QUATRE = 4    # Plafond 100 000 F
    CINQ = 5      # Plafond maximum 150 000 F

    @property
    def plafond_francs(self) -> int:
        return PLAFONDS[self.value]


class EtatClient(Enum):
    """État d'un client tel qu'affiché dans l'interface."""

    BLOQUE = "bloque"
    GRID_ZERO = "palier_0"
    PRET_EN_COURS = "pret_en_cours"
    GRID_UN = "palier_1"
    GRID_DEUX = "palier_2"
    GRID_TROIS = "palier_3"
    GRID_QUATRE = "palier_4"
    GRID_CINQ = "palier_5"


# --- Helpers paliers --------------------------------------------------------

def palier_vers_plafond(palier: int) -> int:
    """Convertit un numéro de palier en plafond de prêt (francs)."""
    return Palier(int(palier)).plafond_francs


def plafond_vers_plafond(plafond: int) -> int:
    """Retrouve le numéro de palier correspondant à un plafond."""
    for p in Palier:
        if p.plafond_francs == plafond:
            return p.value
    raise ValueError(f"Aucun palier pour le plafond {plafond}")


def get_palier_info(palier: int) -> dict:
    """Informations complètes d'un palier."""
    try:
        p = Palier(int(palier))
    except (ValueError, TypeError):
        return {"valeur": palier, "plafond_francs": None,
                "libelle": f"Inconnu ({palier})", "bloque": False}

    libelles = {
        -1: "Bloqué",
        0: "Dépôt (nouveau client)",
        1: "Premier palier",
        2: "Deuxième palier",
        3: "Troisième palier",
        4: "Quatrième palier",
        5: "Cinquième palier (maximum)",
    }
    return {
        "valeur": p.value,
        "plafond_francs": p.plafond_francs,
        "libelle": libelles.get(p.value, "Inconnu"),
        "bloque": p.value == PALIER_BLOQUE,
    }


# --- Conditions d'octroi d'un prêt (README §6.7) ---------------------------

def peut_emprunter(palier_client: int, montant_demande: int,
                   a_pret_en_cours: bool = False,
                   client_valide: bool = True) -> tuple[bool, str]:
    """
    Détermine si un client peut emprunter.

    1. client non bloqué (palier 0 à 5) et validé ;
    2. aucun prêt en cours ;
    3. montant <= plafond du palier et <= 150 000 F.
    """
    try:
        p = Palier(int(palier_client))
    except (ValueError, TypeError):
        return False, "Palier inconnu"

    if not client_valide:
        return False, "Compte client non validé"

    if p == Palier.NEG_UN:
        return False, "Client bloqué (palier -1) : aucun prêt possible"

    if a_pret_en_cours:
        return False, "Le client a déjà un prêt en cours"

    if montant_demande <= 0:
        return False, "Le montant demandé doit être positif"

    if montant_demande > PLAFOND_ABSOLU:
        return False, f"Le plafond maximum est de {PLAFOND_ABSOLU:,} F".replace(",", " ")

    if montant_demande > p.plafond_francs:
        return False, (
            f"Montant {montant_demande:,} F supérieur au plafond de "
            f"{p.plafond_francs:,} F du palier {p.value}"
        ).replace(",", " ")

    return True, ""


# --- Actif global et plafond global (README §6.8) --------------------------

def actif_global(valeur_stock: int, prets_en_cours: int, liquidites: int) -> int:
    """actif global = valeur du stock + prêts en cours + liquidités restantes."""
    return int(valeur_stock) + int(prets_en_cours) + int(liquidites)


def plafond_global(actif: int) -> int:
    """plafond global = actif global / 5."""
    return max(0, int(actif) // 5)


def verifier_limite_globale(actif: int, prets_en_cours: int, montant: int) -> tuple[bool, str]:
    """Vérifie que prêts en cours + nouveau prêt <= actif / 5."""
    plafond = plafond_global(actif)
    total = int(prets_en_cours) + int(montant)
    if total > plafond:
        return False, (
            f"Limite globale atteinte : prêts en cours + nouveau prêt "
            f"({total:,} F) > plafond global ({plafond:,} F).".replace(",", " ")
        )
    return True, ""


# --- Délais et remboursement (README §6.3) ---------------------------------

def calculer_date_echeance(date_accord: date, delai_jours: int = DELAI_JOURS) -> date:
    """Date d'échéance : date d'accord + 15 jours."""
    return date_accord + timedelta(days=delai_jours)


def evaluer_paiement(jours_ecoule: int) -> dict:
    """Qualifie un paiement selon le nombre de jours écoulés depuis l'accord."""
    if jours_ecoule <= DELAI_JOURS:
        return {"dans_delai": True, "dans_marge": False, "en_retard": False,
                "statut": "en_regle"}
    if jours_ecoule <= DELAI_MAX_JOURS:
        return {"dans_delai": False, "dans_marge": True, "en_retard": False,
                "statut": "marge"}
    return {"dans_delai": False, "dans_marge": False, "en_retard": True,
            "statut": "retard"}


def est_dans_delai(date_echeance: date, jours_depuis_accord: int) -> tuple[bool, bool]:
    """Retourne (dans_delai, dans_marge)."""
    q = evaluer_paiement(jours_depuis_accord)
    return q["dans_delai"], q["dans_marge"]


def est_dans_marge_toleree(jours_ecoule: int) -> bool:
    """Vrai si le paiement est dans la marge de 3 jours (16-18)."""
    return 16 <= jours_ecoule <= DELAI_MAX_JOURS


# --- Progression de palier (README §6.4) -----------------------------------

def progression_palier(palier_actuel: int, compte_rds_actuel: int,
                       est_solde_dans_delai: bool) -> dict:
    """
    Met à jour le palier et le compteur après un remboursement.

    - 3 prêts consécutifs soldés dans le délai (<= 15 jours) => palier + 1.
    - Tout retard remet le compteur à zéro et ne fait pas monter le palier.
    """
    palier_actuel = int(palier_actuel)
    compte = int(compte_rds_actuel)

    if not est_solde_dans_delai:
        return {
            "palier": palier_actuel,
            "compte_rds": 0,
            "monte": False,
            "motif": "retard",
        }

    compte = min(compte + 1, 3)
    monte = False
    if compte >= 3 and 0 <= palier_actuel < PALIER_MAX:
        palier_actuel += 1
        compte = 0
        monte = True

    return {
        "palier": palier_actuel,
        "compte_rds": compte,
        "monte": monte,
        "motif": "en_regle",
    }


def client_peut_remonter_palier(palier_actuel: int, compte_rds_consecutifs: int) -> bool:
    """Vrai si le compteur atteint 3 et que le palier n'est pas déjà au maximum."""
    return compte_rds_consecutifs >= 3 and 0 <= palier_actuel < PALIER_MAX


def peut_augmenter_palier(palier_actuel: int,
                          est_soldé_dans_delai: bool) -> tuple[bool, Optional[int]]:
    """Ancienne API conservée : (peut_monter, nouveau_palier)."""
    if not est_soldé_dans_delai:
        return False, None
    nouveau = min(int(palier_actuel) + 1, PALIER_MAX)
    return nouveau > palier_actuel, nouveau


def mise_a_jour_palier_apres_remboursement(
    palier_actuel: int,
    compte_rds_actuel: int,
    est_soldé_dans_delai: bool,
) -> tuple[int, int]:
    """Retourne (nouveau_palier, nouveau_compteur)."""
    resultat = progression_palier(palier_actuel, compte_rds_actuel, est_soldé_dans_delai)
    return resultat["palier"], resultat["compte_rds"]


# --- Retards et rétrogradations (README §6.5) ------------------------------

def palier_apres_retard(palier_initial: int, jours_ecoule: int) -> dict:
    """
    Calcule le palier cible d'un prêt impayé selon la chronologie du README.

    - 1 à 15   : en règle
    - 16 à 18  : marge, palier conservé
    - 19+      : -1 palier, puis -1 palier chaque semaine
    - palier 0 atteint + 1 mois sans paiement : palier -1 (bloqué)

    Le calcul est idempotent : il part du palier au moment de l'accord.
    """
    palier_initial = int(palier_initial)
    jours_ecoule = max(0, int(jours_ecoule))

    if jours_ecoule <= DELAI_JOURS:
        return {"palier": palier_initial, "statut": "en_regle",
                "semaines_retard": 0, "bloque": False}

    if jours_ecoule <= DELAI_MAX_JOURS:
        return {"palier": palier_initial, "statut": "marge",
                "semaines_retard": 0, "bloque": False}

    # Jours 19+ : une rétrogradation, puis une par semaine supplémentaire.
    if palier_initial <= 0:
        jour_arrivee_zero = 0
    else:
        jour_arrivee_zero = DELAI_MAX_JOURS + 1 + 7 * (palier_initial - 1)  # 19, 26, ...

    semaines = 1 + (jours_ecoule - (DELAI_MAX_JOURS + 1)) // 7
    nouveau = max(palier_initial - semaines, 0)

    if nouveau == 0 and jours_ecoule >= jour_arrivee_zero + 30:
        return {"palier": PALIER_BLOQUE, "statut": "bloque",
                "semaines_retard": semaines, "bloque": True}

    return {"palier": nouveau, "statut": "retard",
            "semaines_retard": semaines, "bloque": False}


def applique_retard(palier_actuel: int, jours_ecoule: int) -> int:
    """Applique une rétrogradation ponctuelle (ancienne API)."""
    return palier_apres_retard(palier_actuel, jours_ecoule)["palier"]


# --- État d'un client -------------------------------------------------------

def evaluer_etat_client(palier: int, compte_rds: int, a_pret: bool) -> EtatClient:
    """État global d'un client à partir de son palier et de son prêt en cours."""
    if int(palier) == PALIER_BLOQUE:
        return EtatClient.BLOQUE
    if a_pret:
        return EtatClient.PRET_EN_COURS
    mapping = {
        0: EtatClient.GRID_ZERO,
        1: EtatClient.GRID_UN,
        2: EtatClient.GRID_DEUX,
        3: EtatClient.GRID_TROIS,
        4: EtatClient.GRID_QUATRE,
        5: EtatClient.GRID_CINQ,
    }
    return mapping.get(int(palier), EtatClient.GRID_ZERO)
