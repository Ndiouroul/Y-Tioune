"""
Domain layer — règles métier pures du crédit client direct.

Implémente le README §15 (programme de crédit des clients directs).
Aucune dépendance à Flask/DB.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from enum import Enum
from typing import Any, Dict, Optional

# --- Constantes métier (README §15) -----------------------------------------
PLAFOND_INITIAL = 5_000
PLAFOND_STEP = 5_000
PLAFOND_ABSOLU = 150_000  # plafond maximal du programme
PALIER_MAX = PLAFOND_ABSOLU
PALIER_BLOQUE = -1
DELAI_MAX_JOURS = 45      # échéance contractuelle maximale
RETROGRADE_JOURS = 15     # baisse de 5 000 F tous les 15 jours après échéance

# Compat: anciens paliers (ancienne spec 15k/30k/50k...)
_LEGACY_PLAFONDS = {-1: 0, 0: 15_000, 1: 30_000, 2: 50_000, 3: 75_000, 4: 100_000, 5: 150_000}


def normaliser_plafond(valeur: int) -> int:
    """Normalise une valeur de palier/plafond vers un montant autorisé (FCFA).

    - -1 => bloqué
    - 0..5 => anciennes valeurs de palier (compat)
    - multiples de 5000 => montant autorisé
    """
    try:
        v = int(valeur)
    except Exception:
        return PLAFOND_INITIAL
    if v == PALIER_BLOQUE:
        return PALIER_BLOQUE
    if v in _LEGACY_PLAFONDS:  # compat ancienne grille
        if v == 0:
            return PLAFOND_INITIAL
        return _LEGACY_PLAFONDS[v]
    if v <= 0:
        return PLAFOND_INITIAL
    # arrondi au palier 5000 inférieur dans la grille autorisée
    v = (v // PLAFOND_STEP) * PLAFOND_STEP
    v = max(PLAFOND_INITIAL, min(PLAFOND_ABSOLU, v))
    return v


def plafond_autorise_client(valeur: int) -> int:
    p = normaliser_plafond(valeur)
    return 0 if p == PALIER_BLOQUE else p


# Pour compat templates existants (dict palier->plafond)
PLAFONDS: Dict[int, int] = {PALIER_BLOQUE: 0}
# exposer aussi les montants comme "paliers" affichables
for montant in range(PLAFOND_INITIAL, PLAFOND_ABSOLU + PLAFOND_STEP, PLAFOND_STEP):
    PLAFONDS[montant] = montant
# compat ancienne grille
PLAFONDS.update(_LEGACY_PLAFONDS)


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
    """Compat enum (ancienne API)."""

    NEG_UN = -1
    ZERO = 0
    UN = 1
    DEUX = 2
    TROIS = 3
    QUATRE = 4
    CINQ = 5

    @property
    def plafond_francs(self) -> int:
        return _LEGACY_PLAFONDS[self.value]


class EtatClient(Enum):
    BLOQUE = "bloque"
    GRID_ZERO = "palier_0"
    PRET_EN_COURS = "pret_en_cours"
    GRID_UN = "palier_1"
    GRID_DEUX = "palier_2"
    GRID_TROIS = "palier_3"
    GRID_QUATRE = "palier_4"
    GRID_CINQ = "palier_5"


def palier_vers_plafond(palier: int) -> int:
    """Retourne le plafond autorisé en FCFA pour une valeur de palier/montant."""
    return plafond_autorise_client(palier)


def get_palier_info(palier: int) -> dict:
    p = normaliser_plafond(palier)
    bloque = p == PALIER_BLOQUE
    plafond = 0 if bloque else p
    if bloque:
        libelle = "Bloqué"
    elif plafond == PLAFOND_INITIAL:
        libelle = "Palier initial"
    elif plafond == PLAFOND_ABSOLU:
        libelle = "Palier maximum"
    else:
        libelle = f"Plafond {plafond:,} F".replace(",", " ")
    return {
        "valeur": p,
        "plafond_francs": plafond,
        "libelle": libelle,
        "bloque": bloque,
    }


def peut_emprunter(palier_client: int, montant_demande: int,
                   a_pret_en_cours: bool = False,
                   client_valide: bool = True) -> tuple[bool, str]:
    """
    README §15.2/15.7:
    - client non bloqué et validé
    - aucun prêt en cours
    - montant > 0, montant <= plafond autorisé, montant <= 150 000 F
    """
    p = normaliser_plafond(palier_client)
    if not client_valide:
        return False, "Compte client non validé"
    if p == PALIER_BLOQUE:
        return False, "Crédit bloqué : aucun prêt possible"
    if a_pret_en_cours:
        return False, "Le client a déjà un prêt en cours"
    if montant_demande is None or int(montant_demande) <= 0:
        return False, "Le montant demandé doit être positif"
    montant_demande = int(montant_demande)
    if montant_demande > PLAFOND_ABSOLU:
        return False, f"Le plafond maximum du programme est de {PLAFOND_ABSOLU:,} F".replace(",", " ")
    if montant_demande > p:
        return False, (
            f"Montant {montant_demande:,} F supérieur au plafond autorisé de "
            f"{p:,} F"
        ).replace(",", " ")
    if montant_demande % PLAFOND_STEP != 0:
        return False, "Le montant doit être un multiple de 5 000 F"
    return True, ""


def actif_global(valeur_stock: int, prets_en_cours: int, liquidites: int) -> int:
    """actif global = valeur du stock + prêts en cours + liquidités restantes."""
    return int(valeur_stock) + int(prets_en_cours) + int(liquidites)


def plafond_global(actif: int) -> int:
    """plafond global = actif global / 5."""
    return max(0, int(actif) // 5)


def verifier_limite_globale(actif: int, prets_en_cours: int, montant: int) -> tuple[bool, str]:
    plafond = plafond_global(actif)
    total = int(prets_en_cours) + int(montant)
    if total > plafond:
        return False, (
            f"Limite globale atteinte : prêts en cours + nouveau prêt "
            f"({total:,} F) > plafond global ({plafond:,} F).".replace(",", " ")
        )
    return True, ""


# --- Délais et remboursement (README §15.4/15.5) ----------------------------

def normaliser_duree_pret(duree_jours: int) -> int:
    try:
        d = int(duree_jours)
    except Exception:
        d = 15
    if d <= 0:
        d = 15
    if d > DELAI_MAX_JOURS:
        raise ValueError(f"La durée maximale d'un prêt client direct est de {DELAI_MAX_JOURS} jours")
    return d


def calculer_date_echeance(date_accord: date, delai_jours: int = 15) -> date:
    """Date d'échéance contractuelle (max 45 jours)."""
    delai_jours = normaliser_duree_pret(delai_jours)
    return date_accord + timedelta(days=delai_jours)


def _date_ref(aujourdhui: Optional[date] = None) -> date:
    if aujourdhui is None:
        return date.today()
    if isinstance(aujourdhui, datetime):
        return aujourdhui.date()
    return aujourdhui


def jours_de_retard(date_echeance: date, aujourdhui: Optional[date] = None) -> int:
    ref = _date_ref(aujourdhui)
    return max(0, (ref - date_echeance).days)


def evaluer_paiement_echeance(date_echeance: date, date_paiement: Optional[date] = None) -> dict:
    """Ponctualité par rapport à l'échéance contractuelle (README §15.4/15.5)."""
    ref = _date_ref(date_paiement)
    retard = jours_de_retard(date_echeance, ref)
    if retard <= 0:
        return {"dans_delai": True, "dans_marge": False, "en_retard": False, "statut": "en_regle", "jours_retard": 0}
    return {"dans_delai": False, "dans_marge": False, "en_retard": True, "statut": "retard", "jours_retard": retard}


def evaluer_paiement(jours_ecoule: int) -> dict:
    """Compat ancienne API (jours depuis accord). Conservée pour éviter les imports cassés."""
    if jours_ecoule <= 15:
        return {"dans_delai": True, "dans_marge": False, "en_retard": False, "statut": "en_regle"}
    if jours_ecoule <= 18:
        return {"dans_delai": False, "dans_marge": True, "en_retard": False, "statut": "marge"}
    return {"dans_delai": False, "dans_marge": False, "en_retard": True, "statut": "retard"}


def est_dans_delai(date_echeance: date, jours_depuis_accord: int) -> tuple[bool, bool]:
    q = evaluer_paiement(jours_depuis_accord)
    return q["dans_delai"], q["dans_marge"]


# --- Progression de palier (README §15.3) -----------------------------------

def progression_palier(palier_actuel: int, compte_rds_actuel: int,
                       dans_delai: bool) -> dict:
    """Met à jour le compteur après remboursement intégral.

    L'augmentation effective du plafond se fait sur demande explicite via
    `demander_augmentation_plafond` (README §15.3: le client doit demander).
    """
    plafond = normaliser_plafond(palier_actuel)
    if plafond == PALIER_BLOQUE:
        return {"palier": PALIER_BLOQUE, "compte_rds": int(compte_rds_actuel), "monte": False, "eligible": False}

    if not dans_delai:
        return {"palier": plafond, "compte_rds": 0, "monte": False, "eligible": False}

    nouveau_compte = int(compte_rds_actuel) + 1
    eligible = nouveau_compte >= 3 and plafond < PLAFOND_ABSOLU
    return {"palier": plafond, "compte_rds": nouveau_compte, "monte": False, "eligible": eligible}


def demander_augmentation_plafond(palier_actuel: int, compte_rds_actuel: int) -> dict:
    plafond = normaliser_plafond(palier_actuel)
    compte = int(compte_rds_actuel)
    if plafond == PALIER_BLOQUE:
        return {"ok": False, "palier": PALIER_BLOQUE, "compte_rds": compte, "message": "Crédit bloqué"}
    if plafond >= PLAFOND_ABSOLU:
        return {"ok": False, "palier": plafond, "compte_rds": compte, "message": "Plafond maximal déjà atteint"}
    if compte < 3:
        return {"ok": False, "palier": plafond, "compte_rds": compte, "message": "3 remboursements consécutifs complets et ponctuels requis"}
    nouveau = min(PLAFOND_ABSOLU, plafond + PLAFOND_STEP)
    return {"ok": True, "palier": nouveau, "compte_rds": 0, "message": f"Plafond augmenté à {nouveau:,} F".replace(",", " ")}


# --- Rétrogradation / blocage (README §15.5/15.6/15.7) ----------------------

def palier_apres_retard(plafond_initial_pret: int, jours_ecoule: int = 0, *,
                        date_echeance: Optional[date] = None,
                        aujourdhui: Optional[date] = None) -> dict:
    """
    Calcule l'état du crédit après retard.

    - à l'échéance non remboursée intégralement: retard
    - tous les 15 jours après l'échéance: -5 000 F
    - ne descend pas sous 5 000 F avant blocage
    - si déjà à 5 000 F et encore 15 jours sans remboursement intégral: blocage
    """
    plafond = normaliser_plafond(plafond_initial_pret)
    if plafond == PALIER_BLOQUE:
        return {"palier": PALIER_BLOQUE, "statut": "bloque", "periodes_retard": 0, "bloque": True, "jours_retard": 0}

    if date_echeance is not None:
        retard = jours_de_retard(date_echeance, aujourdhui)
    else:
        # compat ancienne API: jours depuis accord ; on considère retard après 15j
        retard = max(0, int(jours_ecoule) - 15)

    if retard <= 0:
        return {"palier": plafond, "statut": "en_regle", "periodes_retard": 0, "bloque": False, "jours_retard": 0}

    periodes = (retard - 1) // RETROGRADE_JOURS + 1  # 1..15 =>1, 16..30 =>2 etc.

    if plafond <= PLAFOND_INITIAL:
        if periodes >= 2:
            return {"palier": PALIER_BLOQUE, "statut": "bloque", "periodes_retard": periodes, "bloque": True, "jours_retard": retard}
        return {"palier": PLAFOND_INITIAL, "statut": "retard", "periodes_retard": 1, "bloque": False, "jours_retard": retard}

    # nombre de baisses possibles avant d'atteindre 5000
    baisses_possibles = (plafond - PLAFOND_INITIAL) // PLAFOND_STEP
    if periodes <= baisses_possibles:
        nouveau = plafond - periodes * PLAFOND_STEP
        return {"palier": max(PLAFOND_INITIAL, nouveau), "statut": "retard", "periodes_retard": periodes, "bloque": False, "jours_retard": retard}

    # on atteint 5000, puis période suivante => blocage
    periodes_apres_5000 = periodes - baisses_possibles
    if periodes_apres_5000 >= 2:
        return {"palier": PALIER_BLOQUE, "statut": "bloque", "periodes_retard": periodes, "bloque": True, "jours_retard": retard}
    return {"palier": PLAFOND_INITIAL, "statut": "retard", "periodes_retard": periodes, "bloque": False, "jours_retard": retard}


def applique_retard(palier_actuel: int, jours_ecoule: int) -> int:
    """Compat ancienne API."""
    return palier_apres_retard(palier_actuel, jours_ecoule)["palier"]


def evaluer_etat_client(palier: int, compte_rds: int, a_pret: bool) -> EtatClient:
    p = normaliser_plafond(palier)
    if p == PALIER_BLOQUE:
        return EtatClient.BLOQUE
    if a_pret:
        return EtatClient.PRET_EN_COURS
    return EtatClient.GRID_ZERO
