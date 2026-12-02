"""
Ports layer - Interfaces definitions.

Defines the contracts that adapters must implement. The application
use cases depend only on these ports, not on concrete implementations.
"""

from __future__ import annotations

from typing import Optional, Dict, Any, List, Tuple
from datetime import date

from .domain.prets import Palier, ServiceResult, EtatClient, get_palier_info


# ============================================================
# Ports d'entrée (Application vers Infrastructure)
# ============================================================


class ClientPort:
    """Port pour les opérations sur les clients."""

    def enregistrer_client(self, données: Dict[str, Any]) -> ServiceResult:
        """Enregistre un nouveau client. Doit être implémenté par l'adaptateur."""
        raise NotImplementedError

    def get_etat_client(self, client_id: str) -> ServiceResult:
        """Retourne l'état actuel d'un client."""
        raise NotImplementedError


class PretPort:
    """Port pour les opérations sur les prêts."""

    def demander_pret(self, client_id: str, montant: int,
                      stock_ok: bool = True) -> ServiceResult:
        """Dépose une demande de prêt."""
        raise NotImplementedError

    def enregistrer_paiement(self, client_id: str, montant: int,
                             date_paiement: date) -> ServiceResult:
        """Enregistre un paiement sur le prêt en cours."""
        raise NotImplementedError

    def get_état_pret(self, client_id: str) -> ServiceResult:
        """Retourne l'état détaillé du prêt en cours."""
        raise NotImplementedError


class PalierPort:
    """Port pour les opérations sur les paliers."""

    def calculer_nouveau_palier(self, palier_actuel: int,
                                est_soldé_dans_delai: bool,
                                compte_rds_actuel: int) -> ServiceResult:
        """Calcule le nouveau palier suite à un remboursement."""
        raise NotImplementedError

    def appliquer_retard_hebdomadaire(self, clients: List[Dict]) -> ServiceResult:
        """Applique les règles de rétrogradation pour tous les clients."""
        raise NotImplementedError


# ============================================================
# Ports de sortie (Infrastructure vers Application)
# ============================================================


class DonnéesRelativesPort:
    """Port pour accéder aux données relatives au système."""

    def get_stock_valeur(self) -> ServiceResult:
        """Retourne la valeur totale du stock."""
        raise NotImplementedError

    def get_actif_global(self) -> ServiceResult:
        """Retourne la valeur de l'actif global (stock + liquidités + prêts en cours)."""
        raise NotImplementedError

    def get_plafond_global(self) -> ServiceResult:
        """Calcule et retourne le plafond global (actif / 5)."""
        raise NotImplementedError


class StockDisponiblePort:
    """Port pour vérifier la disponibilité des stocks."""

    def stock_disponible_pour_pret(self, produit_id: str, point_vente_id: str) -> bool:
        """Vérifie si un produit est disponible dans un point de vente."""
        raise NotImplementedError


# ============================================================
# Adapters hypothétiques (à implémenter côté infrastructure)
# ============================================================

class ClientPostgresAdapter:
    """Adaptateur PostgreSQL pour le port ClientPort."""

    def __init__(self, session):
        self.session = session

    def enregistrer_client(self, données: Dict[str, Any]) -> ServiceResult:
        from .application.use_cases import inscrire_client
        return inscrire_client(
            nom=données.get("nom", ""),
            prenom=données.get("prenom", ""),
            adresse=données.get("adresse", ""),
        )

    def get_etat_client(self, client_id: str) -> ServiceResult:
        # À implémenter : requête PostgreSQL
        from .application.use_cases import get_infos_client
        return get_infos_client(
            palier=0, compte_rds=0, a_pret=False
        )


class ArangoDBAdapter:
    """Adaptateur ArangoDB pour le port PalierPort."""

    def __init__(self, connection):
        self.connection = connection

    def calculer_nouveau_palier(self, palier_actuel: int,
                                est_soldé_dans_delai: bool,
                                compte_rds_actuel: int) -> ServiceResult:
        from .application.use_cases import evaluer_progression_palier, appliquer_regles_retard
        return evaluer_progression_palier(palier_actuel, est_soldé_dans_delai, compte_rds_actuel)

    def appliquer_retard_hebdomadaire(self, clients: List[Dict]) -> ServiceResult:
        from .application.use_cases import appliquer_regles_retard
        # Traite tous clients selon les règles de retard
        résultats = []
        for c in clients:
            res = appliquer_regles_retard(
                palier_actuel=c.get("palier", 0),
                jours_ecoule=c.get("jours_sans_paiement", 0)
            )
            résultats.append(res)
        return ServiceResult(ok=True, data={"traitements": résultats})


class StockPostgresAdapter:
    """Adaptateur PostgreSQL pour le port StockDisponiblePort."""

    def stock_disponible_pour_pret(self, produit_id: str, point_vente_id: str) -> bool:
        # Requête vers la BDD pour vérifier le stock
        return True  # Placeholder