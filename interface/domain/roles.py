"""Rôles, libellés et chaîne de délégation.

Deux spécifications complémentaires cohabitent :

* ``README.md`` — Maison d'incubation : Admin, RH, Responsable de point, Agent
  de terrain, Extra, Client.
* ``readme_md.md`` — plateforme décentralisée : Dash, Super Admin, Gérant de
  département, Responsable de commune, Responsable de quartier, puis Agent de
  terrain / Responsable de point.

Les rôles historiques restent inchangés ; les rôles territoriaux sont ajoutés
et reliés à la même chaîne de création de comptes.
"""

from __future__ import annotations

ROLE_ADMIN = "admin"
ROLE_RH = "rh"
ROLE_RESPONSABLE = "responsable"
ROLE_AGENT = "agent"
ROLE_EXTRA = "extra"
ROLE_CLIENT = "client"

# Rôles de la plateforme décentralisée (readme_md.md §3).
ROLE_DASH = "dash"
ROLE_SUPER_ADMIN = "super_admin"
ROLE_GERANT = "gerant_departement"
ROLE_RESP_COMMUNE = "responsable_commune"
ROLE_RESP_QUARTIER = "responsable_quartier"
ROLE_REVENDEUR_DIRECT = "revendeur_direct"
ROLE_REVENDEUR_INDIRECT = "revendeur_indirect"

ROLE_LABELS = {
    ROLE_DASH: "Compte Dash (système)",
    ROLE_SUPER_ADMIN: "Super Admin",
    ROLE_ADMIN: "Admin",
    ROLE_GERANT: "Gérant de département",
    ROLE_RESP_COMMUNE: "Responsable de commune",
    ROLE_RESP_QUARTIER: "Responsable de quartier",
    ROLE_RH: "RH",
    ROLE_RESPONSABLE: "Responsable de point",
    ROLE_AGENT: "Agent de terrain",
    ROLE_REVENDEUR_DIRECT: "Revendeur direct",
    ROLE_REVENDEUR_INDIRECT: "Revendeur indirect",
    ROLE_EXTRA: "Compte Extra",
    ROLE_CLIENT: "Client",
}

# Niveaux de responsabilité (plus petit = plus haut).
ROLE_LEVEL = {
    ROLE_DASH: 0,
    ROLE_SUPER_ADMIN: 1,
    ROLE_ADMIN: 1,
    ROLE_GERANT: 2,
    ROLE_RESP_COMMUNE: 3,
    ROLE_RESP_QUARTIER: 4,
    ROLE_RH: 2,
    ROLE_RESPONSABLE: 5,
    ROLE_AGENT: 6,
    ROLE_REVENDEUR_DIRECT: 6,
    ROLE_REVENDEUR_INDIRECT: 6,
    ROLE_EXTRA: 0,
    ROLE_CLIENT: 9,
}

# Rôles autorisés à se connecter à l'espace de gestion.
STAFF_ROLES = (
    ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_GERANT, ROLE_RESP_COMMUNE,
    ROLE_RESP_QUARTIER, ROLE_RH, ROLE_RESPONSABLE, ROLE_AGENT,
    ROLE_REVENDEUR_DIRECT, ROLE_REVENDEUR_INDIRECT, ROLE_EXTRA,
)

# Rôles qui voient l'ensemble des données.
ROLES_GLOBAUX = (ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH)

# Maximum de comptes Extra (README.md §3).
MAX_EXTRA_ACCOUNTS = 3

# Chaîne de recrutement : chaque rôle ne peut créer que les rôles listés.
# Dash (système) crée le compte Admin/Propriétaire. Le Propriétaire (admin/super_admin)
# crée les gérants départementaux. La chaîne territoriale descend ensuite, avec
# validation attendue du propriétaire pour les nominations opérationnelles.
CHAINES_RECRUTEMENT = {
    ROLE_DASH: (ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_GERANT, ROLE_RESP_COMMUNE,
                ROLE_RESP_QUARTIER, ROLE_RESPONSABLE, ROLE_AGENT,
                ROLE_REVENDEUR_DIRECT, ROLE_REVENDEUR_INDIRECT),
    ROLE_SUPER_ADMIN: (ROLE_ADMIN, ROLE_GERANT, ROLE_RH, ROLE_RESP_COMMUNE,
                       ROLE_RESP_QUARTIER, ROLE_RESPONSABLE, ROLE_AGENT,
                       ROLE_REVENDEUR_DIRECT, ROLE_REVENDEUR_INDIRECT),
    ROLE_ADMIN: (ROLE_GERANT, ROLE_RH, ROLE_RESPONSABLE, ROLE_AGENT,
                 ROLE_EXTRA, ROLE_RESP_COMMUNE, ROLE_RESP_QUARTIER,
                 ROLE_REVENDEUR_DIRECT, ROLE_REVENDEUR_INDIRECT),
    ROLE_GERANT: (ROLE_RESP_COMMUNE,),
    ROLE_RESP_COMMUNE: (ROLE_RESP_QUARTIER,),
    ROLE_RESP_QUARTIER: (ROLE_RESPONSABLE, ROLE_AGENT,
                         ROLE_REVENDEUR_DIRECT, ROLE_REVENDEUR_INDIRECT),
    ROLE_RH: (ROLE_RESPONSABLE, ROLE_AGENT,
              ROLE_REVENDEUR_DIRECT, ROLE_REVENDEUR_INDIRECT),
}

# Rôles autorisés à valider un compte client.
ROLES_VALIDATION_CLIENT = (
    ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH, ROLE_AGENT,
    ROLE_RESP_QUARTIER, ROLE_RESP_COMMUNE, ROLE_GERANT,
)

# Rôles autorisés à inscrire un client.
ROLES_INSCRIPTION_CLIENT = (
    ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_AGENT, ROLE_RESP_QUARTIER,
)

# Rôles autorisés à gérer les factures fournisseurs / le stock global.
ROLES_STOCK = (
    ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH, ROLE_GERANT,
    ROLE_RESP_COMMUNE,
)

# Rôles autorisés à piloter les commandes (traitement logistique).
ROLES_COMMANDES = (
    ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH, ROLE_GERANT,
    ROLE_RESP_COMMUNE, ROLE_RESP_QUARTIER, ROLE_RESPONSABLE,
)

# Rôles autorisés à voir la comptabilité consolidée.
ROLES_COMPTABILITE = (
    ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH, ROLE_GERANT,
)


def roles_pour(role: str) -> tuple:
    """Rôles que ``role`` est autorisé à recruter."""
    return CHAINES_RECRUTEMENT.get(role, ())


def peut_creer(acteur_role: str, cible_role: str) -> bool:
    """Vrai si ``acteur_role`` peut créer un compte ``cible_role``."""
    return cible_role in CHAINES_RECRUTEMENT.get(acteur_role, ())


def est_global(role: str) -> bool:
    return role in ROLES_GLOBAUX
