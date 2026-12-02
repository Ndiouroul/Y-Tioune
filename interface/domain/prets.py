"""
Domain layer - Business rules for the loan/palier system.

Pure functions with no dependencies on Flask, databases, or external services.
All rules from the README Section 6 are implemented here.
"""


from __future__ import annotations

from datetime import date, datetime, timedelta
from enum import Enum
from typing import Any, Dict, Optional


class ServiceResult:
    """Résultat standardisé d'un service : succès ou échec avec messages."""

    def __init__(self, ok: bool, message: str = "", data: Optional[Dict[str, Any]] = None,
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
    """Enum des paliers de crédit avec leurs plafonds."""

    NEG_UN = -1  # Client bloqué, aucun prêt
    ZERO = 0     # Palier de départ, plafond 15 000 F
    UN = 1       # Plafond 30 000 F
    DEUX = 2     # Plafond 50 000 F
    TROIS = 3    # Plafond 75 000 F
    QUATRE = 4   # Plafond 100 000 F
    CINQ = 5       # Plafond maximum 150 000 F

    @property
    def plafond_francs(self) -> int:
        """Retourne le plafond maximal du prêt pour ce palier."""
        card = {
            Palier.NEG_UN: 0,
            Palier.ZERO: 15_000,
            Palier.UN: 30_000,
            Palier.DEUX: 50_000,
            Palier.TROIS: 75_000,
            Palier.QUATRE: 100_000,
            Palier.CINQ: 150_000,
        }
        return card[self]


class EtatClient(Enum):
    """État actuel du client basé sur son palier et son historique."""

    BLOQUE = "bloque"      # Palier -1
    GRID_ZERO = "palier_0" # Palier 0, pas de prêt en cours
    PRET_EN_COURS = "pret_en_cours"  # A un prêt en cours
    GRID_UN = "palier_1"   # Palier 1+
    GRID_DEUX = "palier_2"
    GRID_TROIS = "palier_3"
    GRID_QUATRE = "palier_4"
    GRID_CINQ = "palier_5"


def palier_vers_plafond(palier: int) -> int:
    """Convertit un entier de palier en plafond en francs."""
    return Palier(palier).plafond_francs


def plafond_vers_plafond(plafond: int) -> int:
    """Retrouve la valeur du palier correspondant au plafond."""
    for p in Palier:
        if p.plafond_francs == plafond:
            return p.value
    raise ValueError(f"Aucun palier pour le plafond {plafond}")


def peut_emprunter(palier_client: int, montant_demande: int, a_pret_en_cours: bool = False) -> tuple[bool, str]:
    """
    Détermine si un client peut emprunter selon ses règles.

    Returns (autorise, raison).
    """
    try:
        p = Palier(palier_client)
    except ValueError:
        return False, "Palier inconnu"

    # Règle 1: client bloqué ne peut pas emprunter
    if p == Palier.NEG_UN:
        return False, "Client bloqué (palier -1)"

    # Règle 2: client qui a déjà un prêt en cours
    if a_pret_en_cours and p != Palier.NEG_UN:
        return False, "Client déjà un prêt en cours"

    # Règle 3: montant dépasse le plafond du palier
    if montant_demande > p.plafond_francs:
        return False, f"Montant {montant_demande} F dépasse le plafond de {p.plafond_francs} F pour le palier {p.name}"

    # Règle 4: plafond maximum 150 000 F
    if p == Palier.CINQ and montant_demande > 150_000:
        return False, "Le plafond maximum est de 150 000 F"

    return True, ""


def peut_augmenter_palier(palier_actuel: int, est_soldé_dans_delai: bool) -> tuple[bool, Optional[int]]:
    """
    Détermine si un client peut monter d'un palier.

    Règle: 3 prêts consécutifs en règle = palier +1.
    Un retard remet le compteur à 0.

    Returns (peut_monter, nouveau_palier_ou_None).
    """
    if est_soldé_dans_delai:
        # Client en règle : compteur +1, s'il atteint 3, palier +1
        nouveau = palier_actuel + 1
        if nouveau > 5:
            nouveau = 5  # Reste au palier max
        return True, nouveau
    else:
        # Retard : compteur remis à 0, palier inchangé
        return False, None


def applique_retard(palier_actuel: int, jours_ecoule: int) -> int:
    """
    Applique les règles de rétrogradation suite à un retard de paiement.

    Voir README Section 6.5 chronologie des retards.
    """
    if jours_ecoule <= 15:
        # En règle, pas de rétrogradation
        return palier_actuel
    elif 16 <= jours_ecoule <= 18:
        # Marge de 3 jours tolérée mais compteur remis à 0
        # Le client garde son palier mais le compteur de prêts en règle repart à 0
        return palier_actuel
    else:
        # Dès le jour 19 : rétrogradation d'un palier
        nouveau = palier_actuel - 1
        if nouveau < -1:
            nouveau = -1  # Bloqué
        return nouveau


def est_dans_marge_toleree(jours_ecoule: int) -> bool:
    """Vérifie si on est dans la marge de tolérance de 3 jours (16-18)."""
    return 16 <= jours_ecoule <= 18


def calculer_date_echeance(date_accord: date, delai_jours: int = 15) -> date:
    """Calcule la date d'échéance du prêt."""
    return date_accord + timedelta(days=delai_jours)


def est_dans_delai(date_echeance: date, jours_depuis_accord: int) -> tuple[bool, bool]:
    """
    Détermine si le paiement est dans les délais.

    Returns (dans_delai, dans_marge).
    """
    if jours_depuis_accord <= 15:
        return True, False
    elif 16 <= jours_depuis_accord <= 18:
        return False, True  # Hors délai mais marge tolérée
    else:
        return False, False  # Hors délai, pas de marge


def client_peut_remonter_palier(palier_actuel: int, compte_rds_consecutifs: int) -> bool:
    """
    Vérifie si un client peut remonter son palier.

    Besoin de 3 prêts consécutifs en règle.
    """
    return compte_rds_consecutifs >= 3 and palier_actuel < 5


def get_palier_info(palier: int) -> dict:
    """Retourne les informations complètes d'un palier."""
    try:
        p = Palier(palier)
    except ValueError:
        return {"valeur": palier, "plafond": None, "libelle": f"Inconnu ({palier})"}

    seuils = {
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
        "libelle": seuils.get(p.value, "Inconnu"),
    }


# ============================================================
# Fonctions utilitaires pour le système de prêts complet
# ============================================================

def evaluer_etat_client(palier: int, compte_rds: int, a_pret: bool) -> EtatClient:
    """
    État global d'un client basée sur ses attributs.

    :param palier: palier actuel (-1 à 5)
    :param compte_rds: nombre de prêts consécutifs en règle (0 à 3)
    :param a_pret: si le client a un prêt en cours
    :return: EtatClient
    """
    if palier == -1:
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
    if palier in mapping:
        return mapping[palier]
    return EtatClient.GRID_CINQ if palier > 5 else EtatClient.GRID_ZERO


def mise_a_jour_palier_apres_remboursement(
    palier_actuel: int,
    compte_rds_actuel: int,
    est_soldé_dans_delai: bool,
) -> tuple[int, int]:
    """
    Met à jour le palier et le compteur de prêts consécutifs après un remboursement.

    Returns (nouveau_palier, nouveau_compteur_rds).
    """
    if est_soldé_dans_delai:
        nouveau_compte = min(compte_rds_actuel + 1, 3)
        nouveau_palier = palier_actuel
        # Si on a 3 prêts en règle, on peut monter d'un palier (mais c'est le gestionnaire
        # qui décide, pas cette fonction pure)
        return nouveau_palier, nouveau_compte
    else:
        # Retard : compteur remis à 0, palier inchangé (la rétrogradation se fait separately)
        return palier_actuel, 0