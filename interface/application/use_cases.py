"""
Application layer - Use cases for the Y-Tioune system.

Contains the business logic orchestration that uses the domain rules.
These are the "services" that coordinate between ports (interfaces) and domain.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional, Dict, Any

from ...domain.prets import (
    Palier,
    Palier as DomainPalier,
    etat_client,
    peut_emprunter,
    peut_augmenter_palier,
    applique_retard,
    est_dans_marge_toleree,
    calculer_date_echeance,
    est_dans_delai,
    client_peut_remonter_palier,
    get_palier_info,
    mise_a_jour_palier_après_remboursement,
)


class ServiceResult:
    """Résultat standardisé d'un service : succès ou échec avec messages."""

    def __init__(self, ok: bool, message: str = "", data: Optional[Dict] = None,
                 erreur_code: Optional[str] = None):
        self.ok = ok
        self.message = message
        self.data = data or {}
        self.erreur_code = erreur_code

    def __bool__(self):
        return self.ok

    def __repr__(self):
        return f"ServiceResult(ok={self.ok}, code={self.erreur_code})"


# ============================================================
# Use Case: Inscrire un nouveau client
# ============================================================

def inscrire_client(nom: str, prenom: str, adresse: str,
                    date_inscription: Optional[date] = None) -> ServiceResult:
    """
    Inscription d'un nouveau client.

    - Nouveau client démarre au palier 0
    - Compteur de prêts consécutifs en règle = 0
    - Pas de prêt en cours
    """
    if date_inscription is None:
        date_inscription = date.today()

    # Création du client avec état par défaut
    etat_initial = etat_client(palier=0, compte_rds=0, a_pret=False)

    data = {
        "nom": nom,
        "prenom": prenom,
        "adresse": adresse,
        "date_inscription": date_inscription.isoformat(),
        "palier": 0,
        "compte_rds_consecutifs": 0,
        "a_pret_en_cours": False,
        "etat": etat_initial.value,
    }

    return ServiceResult(ok=True, data=data, message="Client inscrit avec succès")


# ============================================================
# Use Case: Accorder un prêt
# ============================================================

def demander_pret(client_palier: int, montant_demande: int,
                  a_pret_en_cours: bool = False,
                  stock_disponible: bool = True,
                  actif_global_valeur: int = 0,
                  prêts_en_cours_total: int = 0) -> ServiceResult:
    """
    Traite une demande de prêt selon les règles Section 6.

    Vérifie :
    1. Client non bloqué
    2. Pas de prêt en cours
    3. Montant ≤ plafond du palier
    4. Limite globale (actif/5)
    """
    # 1. Vérifier si client bloqué
    autorise, raison =peut_emprunter(client_palier, montant_demande, a_pret_en_cours)
    if not autorise:
        return ServiceResult(ok=False, message=raison, erreur_code="CLIENT_BLOQUE")

    # 2. Vérifier limite globale : prêts en cours + nouveau prêt ≤ actif/5
    plafond_global = actif_global_valeur // 5 if actif_global_valeur > 0 else float('inf')
    total_avec_nouveau = prêts_en_cours_total + montant_demande
    if total_avec_nouveau > plafond_global:
        return ServiceResult(
            ok=False,
            message=f"Limite globale atteinte. Actif: {actif_global_valeur} F, "
                    f"plafond global: {plafond_global} F, "
                    f"demandé: {montant_demande} F (encours: {prêts_en_cours_total} F)",
            erreur_code="LIMITE_GLOBALE"
        )

    # 3. Vérifier stock disponible
    if not stock_disponible:
        return ServiceResult(ok=False, message="Produits non disponibles dans le point de vente",
                             erreur_code="STOCK_INDISPONIBLE")

    # Tout est OK - création du prêt
    date_aujourdhui = date.today()
    date_echeance = calculer_date_echeance(date_aujourdhui)

    result_data = {
        "client_palier": client_palier,
        "montant_emprunte": montant_demande,
        "date_contractation": date_aujourdhui.isoformat(),
        "date_echeance": date_echeance.isoformat(),
        "jours_restants": 15,  # Jour de l'accord
        "est_soldé": False,
        "montant_rembourse": 0,
    }

    return ServiceResult(ok=True, data=result_data, message="Prêt accordé avec succès")


# ============================================================
# Use Case: Enregistrer un paiement
# ============================================================

def enregistrer_paiement(montant_paye: int, date_paiement: date,
                         date_contrat: date) -> ServiceResult:
    """
    Enregistre un paiement partiel ou total sur un prêt.

    Returns le nouveau statut du prêt après ce paiement.
    """
    jours_ecoule = (date_paiement - date_contrat).days
    dans_delai, dans_marge = est_dans_delai(date_contrat + timedelta(days=15), jours_ecoule)

    data = {
        "montant_rembourse": montant_paye,
        "jours_ecoule_contrat": jours_ecoule,
        "dans_delai": dans_delai,
        "dans_marge_toleree": dans_marge,
    }

    if dans_delai:
        data["message"] = "Paiement effectué dans les délais"
        data["est_en_regle"] = True
    elif dans_marge:
        data["message"] = "Paiement dans la marge de tolérance (3 jours)"
        data["est_en_regle"] = True  # Marge tolérée = considéré comme en règle pour le compteur
    else:
        data["message"] = "Paiement en retard (hors délai)"
        data["est_en_regle"] = False

    return ServiceResult(ok=True, data=data)


# ============================================================
# Use Case: Vérifier l'évolution du palier
# ============================================================

def evaluer_progression_palier(palier_actuel: int, nouveau_est_soldé: bool,
                               ancien_compte_rds: int) -> ServiceResult:
    """
    Évalue si le client peut monter d'un palier après un remboursement.

    Règle: 3 prêts consécutifs en règle = palier +1.
    """
    peut_monter, nouveau_palier = peut_augmenter_palier(palier_actuel, nouveau_est_soldé)

    data = {
        "palier_actuel": palier_actuel,
        "nouveau_palier_possible": nouveau_palier,
        "peut_monter": peut_monter,
        "ancien_compte_rds": ancien_compte_rds,
    }

    if peut_monter and nouveau_palier > palier_actuel:
        data["message"] = f"Félicitations ! Le client monte au palier {nouveau_palier}"
    else:
        data["message"] = "Pas encore éligible à la montée de palier"

    return ServiceResult(ok=True, data=data)


# ============================================================
# Use Case: Appliquer les retards (traitement planifié)
# ============================================================

def appliquer_regles_retard(palier_actuel: int, jours_ecoule: int) -> ServiceResult:
    """
    Applique les règles de rétrogradation pour les retards de paiement.

    Ce fonction est destinée au traitement planifié (quotidien) décrit
    à la section 6.9 du README.
    """
    nouveau_palier = applique_retard(palier_actuel, jours_ecoule)

    data = {
        "palier_avant": palier_actuel,
        "jours_ecoule": jours_ecoule,
        "nouveau_palier": nouveau_palier,
    }

    if jours_ecoule <= 15:
        data["message"] = "Client en règle, aucun changement"
    elif 16 <= jours_ecoule <= 18:
        data["message"] = "Marge de tolérance de 3 jours - palier conservé, compteur remis à 0"
    else:
        pertes = palier_actuel - nouveau_palier
        data["message"] = f"Rétrogradation de {pertes} palier(x)"

    return ServiceResult(ok=True, data=data)


# ============================================================
# Use Case: Gérer un client bloqué
# ============================================================

def gerer_client_bloqué(palier_actuel: int, dette_soldée: bool,
                        admin_autorise: bool = False) -> ServiceResult:
    """
    Gère le passage au palier -1 (client bloqué) et sa réhabilitation.

    Règles :
    - Palier -1 = client bloqué, plus de prêt possible
    - Seul l'admin peut réhabiliter
    - La dette doit être soldée avant réhabilitation
    - Après réhabilitation, le client repart au palier 0
    """
    if palier_actuel == -1:
        if dette_soldée and admin_autorise:
            # Réhabilitation : retour au palier 0
            data = {
                "palier_avant": -1,
                "action": "rehabilitation",
                "nouveau_palier": 0,
                "message": "Client réhabilité, retourne au palier 0",
            }
            return ServiceResult(ok=True, data=data, message="Client réhabilité avec succès")
        else:
            data = {
                "palier_avant": -1,
                "action": "aucun_acte",
                "nouveau_palier": -1,
                "message": "Client toujours bloqué",
            }
            return ServiceResult(ok=False, data=data, message="Impossible : dette non soldée ou non-admin")

    if palier_actuel >= 0:
        if not dette_soldée:
            # Vérifier si on devrait descendre à -1 (déjà géré par le traitement de retard)
            pass
        data = {
            "palier_avant": palier_actuel,
            "action": "aucun_acte",
            "nouveau_palier": palier_actuel,
            "message": "Client en cours normal",
        }
        return ServiceResult(ok=True, data=data)

    return ServiceResult(ok=False, message="Palier invalide")


# ============================================================
# Use Case: Obtenir le tableau de bord client
# ============================================================

def get_infos_client(palier: int, compte_rds: int, a_pret: bool,
                     jours_ecoule_pret: Optional[int] = None) -> ServiceResult:
    """Retourne un résumé des informations du client pour affichage."""
    etat = etat_client(palier, compte_rds, a_pret)
    infos_palier = get_palier_info(palier)

    data = {
        "etat": etat.value,
        "palier": palier,
        "plafond_max_f": infos_palier["plafond_francs"],
        "compte_rds_consecutifs": compte_rds,
        "a_pret_en_cours": a_pret,
    }

    if jours_ecoule_pret is not None:
        dans_delai, dans_marge = est_dans_delai(
            date.today() - timedelta(days=jours_ecoule_pret),  # simplification
            jours_ecoule_pret
        )
        data["jours_ecoule_pret"] = jours_ecoule_pret
        data["dans_delai"] = dans_delai
        data["dans_marge"] = dans_marge

    return ServiceResult(ok=True, data=data)