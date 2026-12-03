"""Couche application — cas d'usage orchestrant domaine et persistance.

Chaque cas d'usage reçoit une session SQLAlchemy et un « acteur » (utilisateur
connecté) afin de vérifier les droits décrits dans le README (§3).
"""

from __future__ import annotations

import secrets
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import func, or_

from ..domain.facturation import decomposer_lot, valeur_stock_ligne
from ..domain.hierarchie import (
    statut_commande_libelle,
    total_commande,
    transition_autorisee,
    valider_arborescence,
    verifier_disponibilites,
)
from ..domain.prets import (
    DELAI_JOURS,
    PLAFOND_ABSOLU,
    ServiceResult,
    actif_global,
    calculer_date_echeance,
    evaluer_paiement,
    get_palier_info,
    palier_apres_retard,
    peut_emprunter,
    plafond_global,
    progression_palier,
    verifier_limite_globale,
)
from ..domain.roles import (
    MAX_EXTRA_ACCOUNTS,
    ROLE_ADMIN,
    ROLE_AGENT,
    ROLE_CLIENT,
    ROLE_DASH,
    ROLE_EXTRA,
    ROLE_GERANT,
    ROLE_LABELS,
    ROLE_RESP_COMMUNE,
    ROLE_RESP_QUARTIER,
    ROLE_RESPONSABLE,
    ROLE_RH,
    ROLE_SUPER_ADMIN,
    ROLES_GLOBAUX,
    ROLES_INSCRIPTION_CLIENT,
    ROLES_STOCK,
    ROLES_VALIDATION_CLIENT,
    peut_creer,
    roles_pour,
)
from ..infra.db import (
    AuditLog,
    CashSession,
    Client,
    Commande,
    Commune,
    Compte,
    Departement,
    FactureFournisseur,
    Inventaire,
    LigneCommande,
    LigneFacture,
    Merchant,
    Notification,
    Paiement,
    PhoneVerification,
    PointDeVente,
    Pret,
    Produit,
    Quartier,
    StockMovement,
    Utilisateur,
    Vente,
)


# --- Helpers ----------------------------------------------------------------

def _role(acteur: Optional[Utilisateur]) -> str:
    return acteur.role if acteur else ""


def _est_admin(acteur) -> bool:
    """Administrateurs de la plateforme (Dash, Super Admin, Admin)."""
    return _role(acteur) in (ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN)


def _est_rh_ou_admin(acteur) -> bool:
    return _role(acteur) in (ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH)


def _est_responsable_ou_admin(acteur) -> bool:
    return _role(acteur) in (
        ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH,
        ROLE_RESPONSABLE, ROLE_RESP_QUARTIER, ROLE_RESP_COMMUNE, ROLE_GERANT,
    )


def _est_agent_ou_admin(acteur) -> bool:
    return _role(acteur) in (
        ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_AGENT,
        ROLE_RESP_QUARTIER, ROLE_RESP_COMMUNE, ROLE_GERANT,
    )


def _est_global(acteur) -> bool:
    return _role(acteur) in ROLES_GLOBAUX


def _filtre_territorial(query, model, acteur):
    """Applique le périmètre territorial visible par ``acteur``."""
    role = _role(acteur)
    if role in ROLES_GLOBAUX or acteur is None:
        return query
    if role == ROLE_GERANT and acteur.departement_id:
        return query.filter(model.departement_id == acteur.departement_id)
    if role == ROLE_RESP_COMMUNE and acteur.commune_id:
        return query.filter(model.commune_id == acteur.commune_id)
    if role in (ROLE_RESP_QUARTIER, ROLE_AGENT) and acteur.quartier_id:
        return query.filter(model.quartier_id == acteur.quartier_id)
    return query


def get_compte(session) -> Compte:
    compte = session.query(Compte).first()
    if compte is None:
        compte = Compte(liquidites=0)
        session.add(compte)
        session.flush()
    return compte


# --- Authentification -------------------------------------------------------

def authentifier(session, username: str, password: str) -> Optional[Utilisateur]:
    user = (session.query(Utilisateur)
            .filter(func.lower(Utilisateur.username) == (username or "").strip().lower())
            .first())
    if user and user.actif and user.check_password(password or ""):
        return user
    return None


def lister_utilisateurs(session, acteur=None) -> List[Utilisateur]:
    query = session.query(Utilisateur)
    role = _role(acteur)
    if role not in ROLES_GLOBAUX:
        if acteur is None:
            return []
        if role == ROLE_GERANT and acteur.departement_id:
            query = query.filter(Utilisateur.departement_id == acteur.departement_id)
        elif role == ROLE_RESP_COMMUNE and acteur.commune_id:
            query = query.filter(Utilisateur.commune_id == acteur.commune_id)
        elif role in (ROLE_RESP_QUARTIER, ROLE_AGENT) and acteur.quartier_id:
            query = query.filter(Utilisateur.quartier_id == acteur.quartier_id)
        else:
            query = query.filter(Utilisateur.id == acteur.id)
    return query.order_by(Utilisateur.role, Utilisateur.nom).all()


def lister_nominations_en_attente(session, acteur=None) -> List[Utilisateur]:
    if _role(acteur) not in (ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN):
        return []
    return (session.query(Utilisateur)
            .filter(Utilisateur.validation_statut == "en_attente")
            .order_by(Utilisateur.created_at.desc()).all())


def valider_nomination(session, user_id: int, acteur=None) -> ServiceResult:
    if _role(acteur) not in (ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN):
        return ServiceResult(False, "Validation réservée à l'administrateur/propriétaire", erreur_code="DROIT_REFUSE")
    user = session.get(Utilisateur, user_id)
    if not user:
        return ServiceResult(False, "Utilisateur introuvable")
    user.validation_statut = "valide"
    user.valide_par = acteur.id
    user.valide_le = datetime.utcnow()
    if not user.activation_token:
        user.actif = True
    session.commit()
    journaliser(session, "user.validate_nomination", acteur, "utilisateur", user.id, user.role)
    return ServiceResult(True, f"Nomination validée pour {user.username}.", data={"id": user.id})


def _generer_activation(user: Utilisateur, jours: int = 7) -> str:
    token = secrets.token_urlsafe(32)
    user.activation_token = token
    user.activation_expires = datetime.utcnow() + timedelta(days=jours)
    user.actif = False
    return token


def creer_utilisateur(session, role: str, username: str, password: str = "",
                      nom: str = "", prenom: str = "",
                      point_id: Optional[int] = None,
                      acteur: Optional[Utilisateur] = None,
                      email: str = "", telephone: str = "",
                      adresse: str = "",
                      departement_id: Optional[int] = None,
                      commune_id: Optional[int] = None,
                      quartier_id: Optional[int] = None,
                      envoyer_mail: bool = True) -> ServiceResult:
    """Recrutement selon la chaîne de délégation.

    Chaque autorité ne peut créer que les rôles de ``CHAINES_RECRUTEMENT``.
    Le compte est inactif tant que le lien d'activation n'a pas été utilisé
    (readme_md.md §3).
    """
    role = (role or "").strip()
    if role not in ROLE_LABELS or role == ROLE_CLIENT:
        return ServiceResult(False, "Rôle invalide", erreur_code="ROLE_INVALIDE")

    acteur_role = _role(acteur)
    if acteur is not None and not peut_creer(acteur_role, role):
        return ServiceResult(
            False,
            f"Votre rôle ({ROLE_LABELS.get(acteur_role, acteur_role)}) ne peut pas "
            f"créer un compte {ROLE_LABELS.get(role, role)}",
            erreur_code="DROIT_REFUSE")

    # Tous les comptes créés par invitation passent par validation e-mail + finalisation.
    validation_statut = "en_attente_email"
    valide_par = getattr(acteur, "id", None) if acteur else None
    valide_le = None

    if role == ROLE_EXTRA:
        total_extra = session.query(Utilisateur).filter(
            Utilisateur.role == ROLE_EXTRA).count()
        if total_extra >= MAX_EXTRA_ACCOUNTS:
            return ServiceResult(False, f"Maximum {MAX_EXTRA_ACCOUNTS} comptes Extra atteint",
                                 erreur_code="MAX_EXTRA")

    email = (email or "").strip().lower()
    if not email:
        return ServiceResult(False, "L'adresse e-mail est requise pour envoyer le lien d'activation.",
                             erreur_code="EMAIL_REQUIS")

    username = (username or "").strip().lower()
    if not username:
        base = email.split("@")[0].replace(".", "_").replace("-", "_")[:20] or "user"
        username = f"{base}_{secrets.token_hex(3)}"
    if session.query(Utilisateur).filter(func.lower(Utilisateur.username) == username).first():
        return ServiceResult(False, "Cet identifiant existe déjà",
                             erreur_code="USERNAME_EXISTE")

    erreur = valider_arborescence(departement_id, commune_id, quartier_id)
    if erreur:
        return ServiceResult(False, erreur, erreur_code="ARBORESCENCE")

    # Un rattachement implicite découle du créateur (délégation territoriale).
    if acteur is not None:
        departement_id = departement_id or acteur.departement_id
        commune_id = commune_id or acteur.commune_id
        quartier_id = quartier_id or acteur.quartier_id

    user = Utilisateur(username=username, role=role, nom=(nom or "").strip(),
                       prenom=(prenom or "").strip(),
                       email=email,
                       telephone=(telephone or "").strip(),
                       adresse=(adresse or "").strip(),
                       point_id=point_id,
                       departement_id=departement_id,
                       commune_id=commune_id,
                       quartier_id=quartier_id,
                       created_by=acteur.id if acteur else None,
                       validation_statut=validation_statut,
                       valide_par=valide_par,
                       valide_le=valide_le)
    user.set_password(password or secrets.token_urlsafe(12))
    token = _generer_activation(user)
    user.actif = False  # activé via lien email
    session.add(user)
    session.flush()

    # Rattachement inverse (gérant de département, responsable de commune…).
    if role == ROLE_GERANT and departement_id:
        departement = session.get(Departement, departement_id)
        if departement and not departement.gerant_id:
            departement.gerant_id = user.id
    if role == ROLE_RESP_COMMUNE and commune_id:
        commune = session.get(Commune, commune_id)
        if commune and not commune.responsable_id:
            commune.responsable_id = user.id
    if role == ROLE_RESP_QUARTIER and quartier_id:
        quartier = session.get(Quartier, quartier_id)
        if quartier and not quartier.responsable_id:
            quartier.responsable_id = user.id

    session.commit()

    lien = f"/activation/{token}"
    message = f"{ROLE_LABELS.get(role, role)} créé. Un lien d'activation a été généré."
    
    if envoyer_mail and user.email:
        from ..infra.mail import envoyer_lien_activation
        envoye = envoyer_lien_activation(user, lien)
        if envoye:
            message += " E-mail d'activation envoyé."
        else:
            message += " (SMTP non configuré : lien affiché ci-dessous.)"

    return ServiceResult(True, message=message, data={
        "id": user.id,
        "activation_url": lien,
        "activation_token": token,
        "role": role,
        "validation_statut": validation_statut,
    })


def utilisateur_par_token(session, token: str) -> Optional[Utilisateur]:
    if not token:
        return None
    user = (session.query(Utilisateur)
            .filter(Utilisateur.activation_token == token).first())
    if user and user.activation_expires and user.activation_expires < datetime.utcnow():
        return None
    return user


def activer_compte(session, token: str, password: str, confirmation: str = "",
                   nom: str = "", prenom: str = "",
                   telephone: str = "", adresse: str = "",
                   username: str = "") -> ServiceResult:
    """Finalisation d'un compte via lien sécurisé. L'utilisateur définit son pseudo/mot de passe."""
    user = utilisateur_par_token(session, token)
    if user is None:
        return ServiceResult(False, "Lien d'activation invalide ou expiré",
                             erreur_code="TOKEN_INVALIDE")
    username = (username or "").strip().lower()
    if username:
        existe = session.query(Utilisateur).filter(
            func.lower(Utilisateur.username) == username,
            Utilisateur.id != user.id).first()
        if existe:
            return ServiceResult(False, "Ce pseudonyme est déjà utilisé.", erreur_code="USERNAME_EXISTE")
        user.username = username
    if not password or len(password) < 6:
        return ServiceResult(False, "Le mot de passe doit contenir au moins 6 caractères")
    if confirmation and password != confirmation:
        return ServiceResult(False, "La confirmation ne correspond pas")
    user.set_password(password)
    if nom.strip():
        user.nom = nom.strip()
    if prenom.strip():
        user.prenom = prenom.strip()
    if telephone.strip():
        user.telephone = telephone.strip()
    if adresse.strip():
        user.adresse = adresse.strip()
    # Activation par lien email = validation de l'adresse et finalisation du compte.
    user.validation_statut = "valide"
    user.valide_le = datetime.utcnow()
    user.actif = True
    msg = "Compte activé. Vous pouvez vous connecter."
    user.activation_token = None
    user.activation_expires = None
    user.must_change_password = False

    # Synchroniser le profil client lié
    if user.role == ROLE_CLIENT:
        client = session.query(Client).filter(Client.user_id == user.id).first()
        if client:
            client.nom = user.nom or client.nom
            client.prenom = user.prenom or client.prenom
            client.adresse = user.adresse or client.adresse
            if user.telephone:
                client.telephone = user.telephone
    session.commit()
    return ServiceResult(True, msg,
                         data={"username": user.username, "role": user.role,
                               "validation_statut": getattr(user, "validation_statut", "valide")})


# --- Points de vente (README §4) -------------------------------------------

def lister_points(session, acteur: Optional[Utilisateur] = None) -> List[PointDeVente]:
    query = session.query(PointDeVente).order_by(PointDeVente.nom)
    role = _role(acteur)
    if role == ROLE_RESPONSABLE and acteur and acteur.point_id:
        query = query.filter(PointDeVente.id == acteur.point_id)
    elif role == ROLE_CLIENT and acteur:
        # Un client ne voit que le point de son dossier.
        client = (session.query(Client)
                  .filter(Client.user_id == acteur.id).first())
        if client and client.point_id:
            query = query.filter(PointDeVente.id == client.point_id)
        elif client and client.quartier_id:
            query = query.filter(PointDeVente.quartier_id == client.quartier_id)
    else:
        query = _filtre_territorial(query, PointDeVente, acteur)
    return query.all()


def creer_point(session, nom: str, adresse: str = "",
                acteur: Optional[Utilisateur] = None,
                departement_id: Optional[int] = None,
                commune_id: Optional[int] = None,
                quartier_id: Optional[int] = None) -> ServiceResult:
    if not _est_rh_ou_admin(acteur) and _role(acteur) not in (
            ROLE_GERANT, ROLE_RESP_COMMUNE, ROLE_RESP_QUARTIER):
        return ServiceResult(False, "Droit refusé : création de point réservée",
                             erreur_code="DROIT_REFUSE")
    if not (nom or "").strip():
        return ServiceResult(False, "Le nom du point est requis")

    erreur = valider_arborescence(departement_id, commune_id, quartier_id)
    if erreur:
        return ServiceResult(False, erreur, erreur_code="ARBORESCENCE")

    if acteur is not None:
        departement_id = departement_id or acteur.departement_id
        commune_id = commune_id or acteur.commune_id
        quartier_id = quartier_id or acteur.quartier_id

    point = PointDeVente(nom=nom.strip(), adresse=(adresse or "").strip(),
                         departement_id=departement_id,
                         commune_id=commune_id, quartier_id=quartier_id)
    session.add(point)
    session.commit()
    return ServiceResult(True, message="Point de vente créé", data={"id": point.id})


def affecter_responsable(session, point_id: int, user_id: int,
                         acteur: Optional[Utilisateur] = None) -> ServiceResult:
    if not _est_rh_ou_admin(acteur):
        return ServiceResult(False, "Droit refusé", erreur_code="DROIT_REFUSE")
    point = session.get(PointDeVente, point_id)
    user = session.get(Utilisateur, user_id)
    if not point or not user or user.role != ROLE_RESPONSABLE:
        return ServiceResult(False, "Point ou responsable invalide")
    point.responsable_id = user.id
    user.point_id = point.id
    session.commit()
    return ServiceResult(True, message="Responsable affecté au point")


def approvisionner_point(session, point_id: int, produit_id: int, quantite: int,
                         acteur: Optional[Utilisateur] = None) -> ServiceResult:
    if not _est_rh_ou_admin(acteur):
        return ServiceResult(False, "Seuls l'admin et les RH gèrent les stocks",
                             erreur_code="DROIT_REFUSE")
    if quantite <= 0:
        return ServiceResult(False, "Quantité invalide")
    point = session.get(PointDeVente, point_id)
    produit = session.get(Produit, produit_id)
    if not point or not produit:
        return ServiceResult(False, "Point ou produit introuvable")
    if produit.stock_global < quantite:
        return ServiceResult(False, f"Stock global insuffisant ({produit.stock_global} disponibles)")

    produit.stock_global -= quantite
    ligne = session.query(Inventaire).filter_by(
        point_id=point.id, produit_id=produit.id).first()
    if ligne is None:
        ligne = Inventaire(point_id=point.id, produit_id=produit.id, quantite=0)
        session.add(ligne)
    ligne.quantite += quantite
    session.add(StockMovement(
        produit_id=produit.id, quantite=quantite, unite=produit.unite_base or "unité",
        source_type="stock_general", destination_type="point", destination_id=point.id,
        type_mouvement="transfert", reference=f"APPRO-{point.id}-{produit.id}",
        motif="Approvisionnement point", statut="valide",
        auteur_id=getattr(acteur, "id", None),
    ))
    session.commit()
    return ServiceResult(True, message="Point approvisionné")


# --- Produits ---------------------------------------------------------------

def lister_produits(session) -> List[Produit]:
    return session.query(Produit).order_by(Produit.categorie, Produit.nom).all()


def creer_produit(session, nom: str, categorie: str, prix_achat: int,
                  prix_vente: int, stock_global: int = 0,
                  acteur: Optional[Utilisateur] = None) -> ServiceResult:
    if not _est_rh_ou_admin(acteur):
        return ServiceResult(False, "Seuls l'admin et les RH gèrent les produits",
                             erreur_code="DROIT_REFUSE")
    if not (nom or "").strip():
        return ServiceResult(False, "Le nom du produit est requis")
    if prix_achat < 0 or prix_vente < 0 or stock_global < 0:
        return ServiceResult(False, "Valeurs invalides")
    produit = Produit(nom=nom.strip(), categorie=(categorie or "denrée").strip(),
                      prix_achat=prix_achat, prix_vente=prix_vente,
                      stock_global=stock_global)
    session.add(produit)
    session.commit()
    return ServiceResult(True, message="Produit créé", data={"id": produit.id})


def inventaire_point(session, point_id: int) -> List[Dict[str, Any]]:
    lignes = (session.query(Inventaire)
              .join(Produit)
              .filter(Inventaire.point_id == point_id)
              .order_by(Produit.nom).all())
    return [
        {"produit": ligne.produit, "quantite": ligne.quantite,
         "valeur": ligne.quantite * ligne.produit.prix_achat}
        for ligne in lignes
    ]


# --- Clients (README §5) ----------------------------------------------------

def inscrire_client(session, nom: str, prenom: str, adresse: str,
                    acteur: Optional[Utilisateur],
                    point_id: Optional[int] = None,
                    photo_profil: str = "",
                    photo_identite: str = "",
                    telephone: str = "",
                    quartier_id: Optional[int] = None,
                    email: str = "") -> ServiceResult:
    if _role(acteur) not in ROLES_INSCRIPTION_CLIENT:
        return ServiceResult(False, "Seuls les agents de terrain inscrivent les clients",
                             erreur_code="DROIT_REFUSE")

    email = (email or "").strip().lower()
    nom = (nom or "").strip()
    prenom = (prenom or "").strip()

    # Flux README 3.2: agent saisit uniquement email + point, client finalise via lien.
    invite_flow = bool(email) and (not nom or not prenom)
    if not invite_flow and (not nom or not prenom):
        return ServiceResult(False, "Nom et prénom requis, ou fournissez un e-mail pour l'invitation.")

    if acteur is not None:
        quartier_id = quartier_id or acteur.quartier_id

    client = Client(
        nom=nom or "En attente", prenom=prenom or "Client", adresse=(adresse or "").strip(),
        telephone=(telephone or "").strip(),
        photo_profil=photo_profil or None, photo_identite=photo_identite or None,
        palier=0, compte_rds=0, bloque=False, valide=False,
        agent_id=acteur.id if acteur else None,
        point_id=point_id or (acteur.point_id if acteur else None),
        quartier_id=quartier_id,
    )
    session.add(client)
    session.flush()

    username = f"client{client.id}"
    if email:
        base = email.split("@")[0].replace(".", "_").replace("-", "_")[:20] or username
        candidate = base
        i = 1
        while session.query(Utilisateur).filter(func.lower(Utilisateur.username) == candidate.lower()).first():
            i += 1
            candidate = f"{base}{i}"
        username = candidate

    user = Utilisateur(username=username, role=ROLE_CLIENT,
                       nom=client.nom, prenom=client.prenom, email=email,
                       point_id=client.point_id, quartier_id=client.quartier_id,
                       created_by=acteur.id if acteur else None)
    user.set_password(secrets.token_urlsafe(12))
    token = _generer_activation(user)
    user.actif = False
    session.add(user)
    session.flush()
    client.user_id = user.id
    session.commit()

    message = "Client inscrit. Compte en attente de validation."
    activation_url = f"/activation/{token}"
    if email:
        from ..infra.mail import envoyer_lien_activation
        envoye = envoyer_lien_activation(user, activation_url)
        message = "Invitation client envoyée par e-mail." if envoye else "Client créé. Lien d'activation généré (SMTP non configuré)."
    return ServiceResult(
        True,
        message=message,
        data={"id": client.id, "username": username,
              "activation_url": activation_url,
              "palier_info": get_palier_info(0)},
    )


def valider_client(session, client_id: int,
                   acteur: Optional[Utilisateur]) -> ServiceResult:
    if _role(acteur) not in ROLES_VALIDATION_CLIENT:
        return ServiceResult(False, "Droit refusé", erreur_code="DROIT_REFUSE")
    client = session.get(Client, client_id)
    if not client:
        return ServiceResult(False, "Client introuvable")
    client.valide = True
    session.commit()
    return ServiceResult(True, message="Compte client validé", data={"id": client.id})


def lister_clients(session, acteur: Optional[Utilisateur] = None) -> List[Client]:
    query = session.query(Client)
    role = _role(acteur)
    if role in ROLES_GLOBAUX or acteur is None:
        pass
    elif role == ROLE_GERANT and acteur.departement_id:
        query = query.filter(Client.point_id.in_(
            session.query(PointDeVente.id).filter(
                PointDeVente.departement_id == acteur.departement_id)))
    elif role == ROLE_RESP_COMMUNE and acteur.commune_id:
        query = query.filter(Client.point_id.in_(
            session.query(PointDeVente.id).filter(
                PointDeVente.commune_id == acteur.commune_id)))
    elif role == ROLE_RESP_QUARTIER and acteur.quartier_id:
        query = query.filter(Client.quartier_id == acteur.quartier_id)
    elif role == ROLE_AGENT:
        query = query.filter(Client.agent_id == acteur.id)
    elif role == ROLE_RESPONSABLE and acteur.point_id:
        query = query.filter(Client.point_id == acteur.point_id)
    elif role == ROLE_CLIENT:
        query = query.filter(Client.user_id == (acteur.id if acteur else -1))
    return query.order_by(Client.nom, Client.prenom).all()


def get_client(session, client_id: int) -> Optional[Client]:
    return session.get(Client, client_id)


def photo_client(session, client_id: int, kind: str) -> Optional[str]:
    client = session.get(Client, client_id)
    if not client:
        return None
    return client.photo_identite if kind == "identite" else client.photo_profil


def get_pret_actif(session, client_id: int) -> Optional[Pret]:
    return (session.query(Pret)
            .filter(Pret.client_id == client_id,
                    Pret.statut.in_(("en_cours", "en_retard", "bloque")))
            .order_by(Pret.date_accord.desc()).first())


def historique_client(session, client_id: int) -> List[Pret]:
    return (session.query(Pret)
            .filter(Pret.client_id == client_id)
            .order_by(Pret.date_accord.desc()).all())


# --- Situation financière (README §6.8) ------------------------------------

def valeur_stock(session) -> int:
    total = 0
    for produit in session.query(Produit).all():
        quantite_points = (session.query(func.coalesce(func.sum(Inventaire.quantite), 0))
                           .filter(Inventaire.produit_id == produit.id).scalar() or 0)
        total += int(produit.prix_achat) * (int(produit.stock_global) + int(quantite_points))
    return total


def prets_en_cours_montant(session) -> int:
    prets = (session.query(Pret)
             .filter(Pret.statut.in_(("en_cours", "en_retard", "bloque"))).all())
    return sum(p.montant_restant for p in prets)


def situation_actif(session) -> Dict[str, Any]:
    stock = valeur_stock(session)
    prets = prets_en_cours_montant(session)
    liquides = int(get_compte(session).liquidites)
    actif = actif_global(stock, prets, liquides)
    return {
        "valeur_stock": stock,
        "prets_en_cours": prets,
        "liquidites": liquides,
        "actif_global": actif,
        "plafond_global": plafond_global(actif),
        "marge_disponible": max(0, plafond_global(actif) - prets),
    }


# --- Prêts (README §6.7) ----------------------------------------------------

def accorder_pret(session, client_id: int, point_id: int, produit_id: int,
                  quantite: int, acteur: Optional[Utilisateur]) -> ServiceResult:
    if not _est_responsable_ou_admin(acteur):
        return ServiceResult(False, "Seul le responsable de point accorde un prêt",
                             erreur_code="DROIT_REFUSE")

    client = session.get(Client, client_id)
    point = session.get(PointDeVente, point_id)
    produit = session.get(Produit, produit_id)
    if not client or not point or not produit:
        return ServiceResult(False, "Client, point ou produit introuvable")
    if quantite <= 0:
        return ServiceResult(False, "Quantité invalide")

    # Un responsable ne prête que dans son propre point.
    if _role(acteur) == ROLE_RESPONSABLE and acteur.point_id and acteur.point_id != point.id:
        return ServiceResult(False, "Ce point n'est pas le vôtre", erreur_code="DROIT_REFUSE")

    # 1-3. Profil client.
    pret_actif = get_pret_actif(session, client.id)
    montant = int(produit.prix_vente) * int(quantite)
    autorise, raison = peut_emprunter(
        palier_client=client.palier,
        montant_demande=montant,
        a_pret_en_cours=pret_actif is not None,
        client_valide=client.valide,
    )
    if not autorise:
        return ServiceResult(False, raison, erreur_code="PRET_REFUSE")

    # 4. Produit disponible dans le point.
    ligne = session.query(Inventaire).filter_by(
        point_id=point.id, produit_id=produit.id).first()
    if ligne is None or ligne.quantite < quantite:
        disponible = ligne.quantite if ligne else 0
        return ServiceResult(
            False,
            f"Produit non disponible en quantité suffisante "
            f"({disponible} en stock au point)",
            erreur_code="STOCK_INDISPONIBLE",
        )

    # 5. Limite globale : prêts en cours + nouveau prêt <= actif / 5.
    situation = situation_actif(session)
    ok, message = verifier_limite_globale(
        situation["actif_global"], situation["prets_en_cours"], montant)
    if not ok:
        return ServiceResult(False, message, erreur_code="LIMITE_GLOBALE")

    if montant > PLAFOND_ABSOLU:
        return ServiceResult(False, "Le montant dépasse le plafond absolu de 150 000 F")

    aujourdhui = date.today()
    pret = Pret(
        client_id=client.id,
        point_id=point.id,
        produit_id=produit.id,
        quantite=quantite,
        montant=montant,
        montant_rembourse=0,
        date_accord=aujourdhui,
        date_echeance=calculer_date_echeance(aujourdhui),
        statut="en_cours",
        palier_initial=client.palier,
        cree_par=acteur.id if acteur else None,
    )
    ligne.quantite -= quantite
    session.add(pret)
    session.commit()

    return ServiceResult(
        True,
        message="Prêt accordé",
        data={
            "pret_id": pret.id,
            "montant": montant,
            "date_accord": pret.date_accord.isoformat(),
            "date_echeance": pret.date_echeance.isoformat(),
            "palier": client.palier,
            "plafond": get_palier_info(client.palier)["plafond_francs"],
        },
    )


def enregistrer_paiement(session, pret_id: int, montant: int,
                         date_paiement: Optional[date],
                         acteur: Optional[Utilisateur]) -> ServiceResult:
    if not _est_responsable_ou_admin(acteur):
        return ServiceResult(False, "Seul le responsable de point valide les paiements",
                             erreur_code="DROIT_REFUSE")
    pret = session.get(Pret, pret_id)
    if not pret:
        return ServiceResult(False, "Prêt introuvable")
    if not pret.est_actif:
        return ServiceResult(False, "Ce prêt est déjà soldé")
    if montant is None or montant <= 0:
        return ServiceResult(False, "Montant invalide")

    if _role(acteur) == ROLE_RESPONSABLE and acteur.point_id and pret.point_id \
            and acteur.point_id != pret.point_id:
        return ServiceResult(False, "Ce prêt appartient à un autre point",
                             erreur_code="DROIT_REFUSE")

    date_paiement = date_paiement or date.today()
    montant = min(int(montant), pret.montant_restant)
    jours = max(0, (date_paiement - pret.date_accord).days)
    evaluation = evaluer_paiement(jours)

    session.add(Paiement(pret_id=pret.id, montant=montant,
                         date_paiement=date_paiement,
                         enregistre_par=acteur.id if acteur else None))
    pret.montant_rembourse += montant

    compte = get_compte(session)
    compte.liquidites = int(compte.liquidites) + montant

    client = pret.client
    promu = False
    nouveau_palier = client.palier
    nouveau_compte = client.compte_rds

    if pret.montant_restant <= 0:
        pret.statut = "solde"
        pret.date_solde = date_paiement
        resultat = progression_palier(
            client.palier, client.compte_rds, evaluation["dans_delai"])
        client.palier = resultat["palier"]
        client.compte_rds = resultat["compte_rds"]
        promu = resultat["monte"]
        nouveau_palier = client.palier
        nouveau_compte = client.compte_rds
        if client.palier >= 0:
            client.bloque = False
        message = ("Prêt soldé dans les délais." if evaluation["dans_delai"]
                   else "Prêt soldé hors délai.")
        if promu:
            message += f" Le client monte au palier {client.palier}."
    else:
        if evaluation["en_retard"]:
            pret.statut = "en_retard"
            client.compte_rds = 0
            nouveau_compte = 0
            message = "Paiement partiel enregistré (hors délai)."
        elif evaluation["dans_marge"]:
            message = "Paiement partiel enregistré dans la marge de tolérance."
        else:
            message = "Paiement partiel enregistré dans les délais."

    session.commit()
    return ServiceResult(True, message=message, data={
        "pret_id": pret.id,
        "montant_paye": montant,
        "montant_restant": pret.montant_restant,
        "jours_ecoules": jours,
        "dans_delai": evaluation["dans_delai"],
        "dans_marge": evaluation["dans_marge"],
        "en_retard": evaluation["en_retard"],
        "statut": pret.statut,
        "promu": promu,
        "palier": nouveau_palier,
        "compte_rds": nouveau_compte,
    })


def lister_prets(session, acteur: Optional[Utilisateur] = None,
                 statut: Optional[str] = None) -> List[Pret]:
    query = session.query(Pret).order_by(Pret.date_accord.desc(), Pret.id.desc())
    role = _role(acteur)
    if role == ROLE_RESPONSABLE and acteur and acteur.point_id:
        query = query.filter(Pret.point_id == acteur.point_id)
    elif role == ROLE_RESP_QUARTIER and acteur and acteur.quartier_id:
        query = query.filter(Pret.client_id.in_(
            session.query(Client.id).filter(Client.quartier_id == acteur.quartier_id)))
    elif role == ROLE_RESP_COMMUNE and acteur and acteur.commune_id:
        query = query.filter(Pret.point_id.in_(
            session.query(PointDeVente.id).filter(
                PointDeVente.commune_id == acteur.commune_id)))
    elif role == ROLE_GERANT and acteur and acteur.departement_id:
        query = query.filter(Pret.point_id.in_(
            session.query(PointDeVente.id).filter(
                PointDeVente.departement_id == acteur.departement_id)))
    elif role == ROLE_AGENT and acteur:
        query = query.filter(Pret.client_id.in_(
            session.query(Client.id).filter(Client.agent_id == acteur.id)))
    elif role == ROLE_CLIENT and acteur:
        query = query.filter(Pret.client_id.in_(
            session.query(Client.id).filter(Client.user_id == acteur.id)))
    if statut:
        query = query.filter(Pret.statut == statut)
    return query.all()


def traiter_retards(session, aujourdhui: Optional[date] = None) -> Dict[str, Any]:
    """
    Traitement planifié (README §6.9) : parcourt les prêts impayés et applique
    les rétrogradations hebdomadaires / le blocage.
    """
    aujourdhui = aujourdhui or date.today()
    prets = (session.query(Pret)
             .filter(Pret.statut.in_(("en_cours", "en_retard", "bloque"))).all())

    bilan = {"traites": 0, "retrogrades": 0, "bloques": 0, "details": []}
    for pret in prets:
        jours = max(0, (aujourdhui - pret.date_accord).days)
        cible = palier_apres_retard(pret.palier_initial, jours)
        client = pret.client
        ancien = client.palier

        if cible["bloque"]:
            client.palier = -1
            client.bloque = True
            pret.statut = "bloque"
            if ancien != -1:
                bilan["bloques"] += 1
        else:
            if cible["statut"] == "retard":
                client.palier = cible["palier"]
                client.bloque = False
                pret.statut = "en_retard"
                if ancien != cible["palier"]:
                    bilan["retrogrades"] += 1
            elif cible["statut"] == "marge":
                pret.statut = "en_cours"
            else:
                pret.statut = "en_cours"

        bilan["traites"] += 1
        if client.palier != ancien:
            bilan["details"].append({
                "pret_id": pret.id,
                "client": client.nom_complet,
                "ancien_palier": ancien,
                "nouveau_palier": client.palier,
                "jours": jours,
            })

    session.commit()
    return bilan


def rehabiliter_client(session, client_id: int,
                       acteur: Optional[Utilisateur]) -> ServiceResult:
    """Réhabilitation d'un client bloqué, réservée à l'admin (README §6.6)."""
    if not _est_admin(acteur):
        return ServiceResult(False, "Seul l'admin peut réhabiliter un client",
                             erreur_code="DROIT_REFUSE")
    client = session.get(Client, client_id)
    if not client:
        return ServiceResult(False, "Client introuvable")
    if client.palier != -1 and not client.bloque:
        return ServiceResult(False, "Ce client n'est pas bloqué")

    # La dette doit être entièrement soldée.
    dette = (session.query(func.coalesce(func.sum(Pret.montant - Pret.montant_rembourse), 0))
             .filter(Pret.client_id == client.id,
                     Pret.statut.in_(("en_cours", "en_retard", "bloque"))).scalar() or 0)
    if int(dette) > 0:
        return ServiceResult(
            False,
            f"Impossible : dette non soldée ({int(dette)} F restants)",
            erreur_code="DETTE_NON_SOLDEE",
        )

    client.palier = 0
    client.compte_rds = 0
    client.bloque = False
    session.commit()
    return ServiceResult(True, message="Client réhabilité : retour au palier 0",
                         data={"client_id": client.id, "palier": 0})


# --- Ventes ----------------------------------------------------------------

def enregistrer_vente(session, point_id: int, produit_id: int, quantite: int,
                      client_id: Optional[int] = None,
                      acteur: Optional[Utilisateur] = None) -> ServiceResult:
    if not _est_responsable_ou_admin(acteur):
        return ServiceResult(False, "Seul le responsable de point effectue une vente",
                             erreur_code="DROIT_REFUSE")
    if quantite <= 0:
        return ServiceResult(False, "Quantité invalide")
    point = session.get(PointDeVente, point_id)
    produit = session.get(Produit, produit_id)
    if not point or not produit:
        return ServiceResult(False, "Point ou produit introuvable")
    if _role(acteur) == ROLE_RESPONSABLE and acteur.point_id and acteur.point_id != point.id:
        return ServiceResult(False, "Ce point n'est pas le vôtre", erreur_code="DROIT_REFUSE")

    ligne = session.query(Inventaire).filter_by(
        point_id=point.id, produit_id=produit.id).first()
    if ligne is None or ligne.quantite < quantite:
        return ServiceResult(False, "Stock insuffisant dans ce point")

    montant = int(produit.prix_vente) * quantite
    ligne.quantite -= quantite
    compte = get_compte(session)
    compte.liquidites = int(compte.liquidites) + montant
    session.add(Vente(point_id=point.id, produit_id=produit.id,
                      client_id=client_id, quantite=quantite, montant=montant,
                      date_vente=date.today(),
                      enregistre_par=acteur.id if acteur else None))
    session.commit()
    return ServiceResult(True, message=f"Vente enregistrée ({montant} F)",
                         data={"montant": montant})


def lister_ventes(session, acteur: Optional[Utilisateur] = None,
                  limite: int = 100) -> List[Vente]:
    query = session.query(Vente).order_by(Vente.date_vente.desc(), Vente.id.desc())
    if _role(acteur) == ROLE_RESPONSABLE and acteur and acteur.point_id:
        query = query.filter(Vente.point_id == acteur.point_id)
    return query.limit(limite).all()


# --- Tableau de bord -------------------------------------------------------

def dashboard_stats(session, acteur: Optional[Utilisateur] = None) -> Dict[str, Any]:
    clients = lister_clients(session, acteur)
    ids = [c.id for c in clients]
    clients_total = len(clients)
    valides = sum(1 for c in clients if c.valide)
    bloques = sum(1 for c in clients if c.palier == -1 or c.bloque)
    en_attente = sum(1 for c in clients if not c.valide)

    prets = lister_prets(session, acteur)
    actifs = [p for p in prets if p.est_actif]
    retards = [p for p in actifs if p.statut in ("en_retard", "bloque")]

    situation = situation_actif(session)

    paliers: Dict[int, int] = defaultdict(int)
    for client in clients:
        paliers[client.palier] += 1

    personnel = []
    if _est_rh_ou_admin(acteur) or _role(acteur) in (
            ROLE_GERANT, ROLE_RESP_COMMUNE, ROLE_RESP_QUARTIER):
        personnel = lister_utilisateurs(session, acteur)

    points = lister_points(session, acteur)
    inventaires = {p.id: inventaire_point(session, p.id) for p in points}

    return {
        "clients_total": clients_total,
        "clients_valides": valides,
        "clients_bloques": bloques,
        "clients_en_attente": en_attente,
        "paliers": dict(sorted(paliers.items())),
        "prets_actifs": len(actifs),
        "prets_retard": len(retards),
        "montant_preté": sum(p.montant for p in prets),
        "montant_restant": sum(p.montant_restant for p in actifs),
        "montant_rembourse": sum(p.montant_rembourse for p in prets),
        "situation": situation,
        "personnel": personnel,
        "points": points,
        "points_actifs": len([p for p in points if p.actif]),
        "produits": session.query(Produit).count(),
        "inventaires": inventaires,
        "derniers_prets": prets[:8],
        "clients_recents": clients[:8],
        "ventes": lister_ventes(session, acteur, limite=8),
        "commandes": lister_commandes(session, acteur, limite=8),
        "commandes_en_attente": sum(
            1 for c in lister_commandes(session, acteur) if c.statut == "en_attente"),
        "factures": lister_factures(session, acteur, limite=5),
        "hierarchie": {
            "departements": lister_departements(session, acteur),
            "communes": lister_communes(session, acteur),
            "quartiers": lister_quartiers(session, acteur),
        },
    }


# --- Analyses socio-économiques (README §8) --------------------------------

def analyses_socio_economiques(session, jours: Optional[int] = None) -> Dict[str, Any]:
    query = session.query(Vente)
    if jours:
        depuis = date.today() - timedelta(days=jours)
        query = query.filter(Vente.date_vente >= depuis)
    ventes = query.order_by(Vente.date_vente).all()

    total_buyers = len({v.client_id for v in ventes if v.client_id is not None})
    par_produit: Dict[int, Dict[str, Any]] = {}
    par_categorie: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"quantite": 0, "montant": 0, "acheteurs": set()})
    par_semaine: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"quantite": 0, "montant": 0})
    par_mois: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"quantite": 0, "montant": 0})

    for vente in ventes:
        produit = vente.produit
        if not produit:
            continue
        ligne = par_produit.setdefault(produit.id, {
            "produit": produit.nom,
            "categorie": produit.categorie,
            "quantite": 0,
            "montant": 0,
            "acheteurs": set(),
            "prix_vente": produit.prix_vente,
        })
        ligne["quantite"] += vente.quantite
        ligne["montant"] += vente.montant
        if vente.client_id:
            ligne["acheteurs"].add(vente.client_id)
            par_categorie[produit.categorie]["acheteurs"].add(vente.client_id)

        par_categorie[produit.categorie]["quantite"] += vente.quantite
        par_categorie[produit.categorie]["montant"] += vente.montant

        semaine = vente.date_vente.strftime("%G-S%V")
        mois = vente.date_vente.strftime("%Y-%m")
        par_semaine[semaine]["quantite"] += vente.quantite
        par_semaine[semaine]["montant"] += vente.montant
        par_mois[mois]["quantite"] += vente.quantite
        par_mois[mois]["montant"] += vente.montant

    produits = []
    for ligne in par_produit.values():
        nb_acheteurs = len(ligne["acheteurs"])
        ligne["acheteurs"] = nb_acheteurs
        ligne["pourcentage_acheteurs"] = (
            round(100 * nb_acheteurs / total_buyers, 1) if total_buyers else 0.0)
        ligne["besoin_estime"] = ligne["quantite"]  # proxy : consommation observée
        produits.append(ligne)
    produits.sort(key=lambda item: item["montant"], reverse=True)

    categories = []
    for nom, ligne in par_categorie.items():
        nb = len(ligne["acheteurs"])
        categories.append({
            "categorie": nom,
            "quantite": ligne["quantite"],
            "montant": ligne["montant"],
            "acheteurs": nb,
            "pourcentage_acheteurs": (
                round(100 * nb / total_buyers, 1) if total_buyers else 0.0),
        })
    categories.sort(key=lambda item: item["montant"], reverse=True)

    return {
        "periode_jours": jours,
        "total_ventes": len(ventes),
        "total_acheteurs": total_buyers,
        "chiffre_affaires": sum(v.montant for v in ventes),
        "produits": produits,
        "categories": categories,
        "par_semaine": dict(sorted(par_semaine.items())),
        "par_mois": dict(sorted(par_mois.items())),
    }


# --- Hiérarchie territoriale (readme_md.md §3) ----------------------------

def lister_departements(session, acteur: Optional[Utilisateur] = None) -> List[Departement]:
    query = session.query(Departement).order_by(Departement.nom)
    role = _role(acteur)
    if role in ROLES_GLOBAUX or acteur is None:
        return query.all()
    if acteur.departement_id:
        return query.filter(Departement.id == acteur.departement_id).all()
    return []


def creer_departement(session, nom: str, code: str = "",
                      acteur: Optional[Utilisateur] = None) -> ServiceResult:
    if _role(acteur) not in (ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN):
        return ServiceResult(False, "Seul le Super Admin crée un département",
                             erreur_code="DROIT_REFUSE")
    if not (nom or "").strip():
        return ServiceResult(False, "Le nom du département est requis")
    if session.query(Departement).filter(
            func.lower(Departement.nom) == nom.strip().lower()).first():
        return ServiceResult(False, "Ce département existe déjà")
    departement = Departement(nom=nom.strip(), code=(code or "").strip().upper())
    session.add(departement)
    session.commit()
    return ServiceResult(True, "Département créé",
                         data={"id": departement.id})


def lister_communes(session, acteur: Optional[Utilisateur] = None,
                    departement_id: Optional[int] = None) -> List[Commune]:
    query = session.query(Commune).order_by(Commune.nom)
    role = _role(acteur)
    if departement_id:
        query = query.filter(Commune.departement_id == departement_id)
    if role in ROLES_GLOBAUX or acteur is None:
        return query.all()
    if role == ROLE_GERANT and acteur.departement_id:
        return query.filter(Commune.departement_id == acteur.departement_id).all()
    if acteur.commune_id:
        return query.filter(Commune.id == acteur.commune_id).all()
    if acteur.departement_id:
        return query.filter(Commune.departement_id == acteur.departement_id).all()
    return []


def creer_commune(session, nom: str, departement_id: int,
                  acteur: Optional[Utilisateur] = None) -> ServiceResult:
    role = _role(acteur)
    if role not in (ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_GERANT):
        return ServiceResult(False, "Droit refusé : création de commune",
                             erreur_code="DROIT_REFUSE")
    departement = session.get(Departement, departement_id)
    if departement is None:
        return ServiceResult(False, "Département introuvable")
    if role == ROLE_GERANT and acteur.departement_id != departement_id:
        return ServiceResult(False, "Vous ne gérez pas ce département",
                             erreur_code="DROIT_REFUSE")
    if not (nom or "").strip():
        return ServiceResult(False, "Le nom de la commune est requis")
    commune = Commune(nom=nom.strip(), departement_id=departement_id)
    session.add(commune)
    session.commit()
    return ServiceResult(True, "Commune créée", data={"id": commune.id})


def lister_quartiers(session, acteur: Optional[Utilisateur] = None,
                     commune_id: Optional[int] = None) -> List[Quartier]:
    query = session.query(Quartier).order_by(Quartier.nom)
    role = _role(acteur)
    if commune_id:
        query = query.filter(Quartier.commune_id == commune_id)
    if role in ROLES_GLOBAUX or acteur is None:
        return query.all()
    if role == ROLE_GERANT and acteur.departement_id:
        return query.filter(Quartier.commune_id.in_(
            session.query(Commune.id).filter(
                Commune.departement_id == acteur.departement_id))).all()
    if acteur.commune_id:
        return query.filter(Quartier.commune_id == acteur.commune_id).all()
    if acteur.quartier_id:
        return query.filter(Quartier.id == acteur.quartier_id).all()
    return []


def creer_quartier(session, nom: str, commune_id: int,
                   acteur: Optional[Utilisateur] = None) -> ServiceResult:
    role = _role(acteur)
    if role not in (ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_GERANT,
                    ROLE_RESP_COMMUNE):
        return ServiceResult(False, "Droit refusé : création de quartier",
                             erreur_code="DROIT_REFUSE")
    commune = session.get(Commune, commune_id)
    if commune is None:
        return ServiceResult(False, "Commune introuvable")
    if role == ROLE_RESP_COMMUNE and acteur.commune_id != commune_id:
        return ServiceResult(False, "Vous ne gérez pas cette commune",
                             erreur_code="DROIT_REFUSE")
    if role == ROLE_GERANT and acteur.departement_id != commune.departement_id:
        return ServiceResult(False, "Vous ne gérez pas ce département",
                             erreur_code="DROIT_REFUSE")
    if not (nom or "").strip():
        return ServiceResult(False, "Le nom du quartier est requis")
    quartier = Quartier(nom=nom.strip(), commune_id=commune_id)
    session.add(quartier)
    session.commit()
    return ServiceResult(True, "Quartier créé", data={"id": quartier.id})


def affecter_autorite(session, niveau: str, zone_id: int, user_id: int,
                      acteur: Optional[Utilisateur] = None) -> ServiceResult:
    """Affecte un gérant / responsable de commune / de quartier à une zone."""
    if _role(acteur) not in (ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN,
                             ROLE_GERANT, ROLE_RESP_COMMUNE):
        return ServiceResult(False, "Droit refusé", erreur_code="DROIT_REFUSE")
    user = session.get(Utilisateur, user_id)
    if user is None:
        return ServiceResult(False, "Utilisateur introuvable")

    if niveau == "departement":
        zone = session.get(Departement, zone_id)
        if zone is None:
            return ServiceResult(False, "Département introuvable")
        if user.role != ROLE_GERANT:
            return ServiceResult(False, "L'utilisateur n'est pas gérant")
        zone.gerant_id = user.id
        user.departement_id = zone.id
    elif niveau == "commune":
        zone = session.get(Commune, zone_id)
        if zone is None:
            return ServiceResult(False, "Commune introuvable")
        if user.role != ROLE_RESP_COMMUNE:
            return ServiceResult(False, "L'utilisateur n'est pas responsable de commune")
        zone.responsable_id = user.id
        user.commune_id = zone.id
        user.departement_id = zone.departement_id
    elif niveau == "quartier":
        zone = session.get(Quartier, zone_id)
        if zone is None:
            return ServiceResult(False, "Quartier introuvable")
        if user.role != ROLE_RESP_QUARTIER:
            return ServiceResult(False, "L'utilisateur n'est pas responsable de quartier")
        zone.responsable_id = user.id
        user.quartier_id = zone.id
        user.commune_id = zone.commune_id
        user.departement_id = zone.commune.departement_id
    else:
        return ServiceResult(False, "Niveau territorial inconnu")

    session.commit()
    return ServiceResult(True, "Autorité affectée")


# --- Catalogue et commandes (readme_md.md §4.A) ---------------------------

def catalogue_client(session, acteur: Optional[Utilisateur] = None,
                     point_id: Optional[int] = None) -> List[dict]:
    """Produits commandables, avec stock et prix de vente."""
    points = lister_points(session, acteur)
    if point_id:
        points = [p for p in points if p.id == point_id]
    lignes = []
    for point in points:
        for ligne in inventaire_point(session, point.id):
            produit = ligne["produit"]
            lignes.append({
                "point": point,
                "produit": produit,
                "quantite": ligne["quantite"],
                "prix_unitaire": produit.prix_vente,
                "prix_base": produit.prix_unitaire_vente or produit.prix_vente,
                "unite_base": produit.unite_base,
            })
    return lignes


def creer_commande(session, client_id: int, point_id: int,
                   lignes: List[Dict[str, Any]],
                   acteur: Optional[Utilisateur] = None,
                   note: str = "") -> ServiceResult:
    client = session.get(Client, client_id)
    point = session.get(PointDeVente, point_id)
    if client is None or point is None:
        return ServiceResult(False, "Client ou point de vente introuvable")
    if _role(acteur) == ROLE_CLIENT and client.user_id != acteur.id:
        return ServiceResult(False, "Vous ne pouvez commander que pour vous",
                             erreur_code="DROIT_REFUSE")
    if _role(acteur) in (ROLE_RESPONSABLE, ROLE_RESP_QUARTIER) and \
            acteur.point_id and acteur.point_id != point.id:
        return ServiceResult(False, "Ce point n'est pas dans votre périmètre",
                             erreur_code="DROIT_REFUSE")

    if not lignes:
        return ServiceResult(False, "La commande doit contenir au moins un produit")

    commande = Commande(client_id=client.id, point_id=point.id,
                        statut="en_attente", montant=0,
                        cree_par=acteur.id if acteur else None,
                        note=(note or "").strip())
    session.add(commande)
    session.flush()

    total = 0
    for demande in lignes:
        try:
            produit_id = int(demande.get("produit_id"))
            quantite = int(demande.get("quantite") or 0)
        except (TypeError, ValueError):
            session.rollback()
            return ServiceResult(False, "Ligne de commande invalide")
        produit = session.get(Produit, produit_id)
        if produit is None or quantite <= 0:
            session.rollback()
            return ServiceResult(False, "Produit ou quantité invalide")
        prix = int(produit.prix_vente)
        montant = prix * quantite
        total += montant
        session.add(LigneCommande(commande_id=commande.id,
                                  produit_id=produit.id, quantite=quantite,
                                  prix_unitaire=prix, montant=montant))

    commande.montant = total
    session.commit()
    return ServiceResult(True, f"Commande #{commande.id} créée ({total} F)",
                         data={"id": commande.id, "montant": total})


def lister_commandes(session, acteur: Optional[Utilisateur] = None,
                     statut: Optional[str] = None,
                     limite: Optional[int] = None) -> List[Commande]:
    query = session.query(Commande).order_by(
        Commande.created_at.desc(), Commande.id.desc())
    role = _role(acteur)
    if role == ROLE_CLIENT and acteur:
        query = query.filter(Commande.client_id.in_(
            session.query(Client.id).filter(Client.user_id == acteur.id)))
    elif role == ROLE_AGENT and acteur:
        query = query.filter(Commande.client_id.in_(
            session.query(Client.id).filter(Client.agent_id == acteur.id)))
    elif role == ROLE_RESPONSABLE and acteur and acteur.point_id:
        query = query.filter(Commande.point_id == acteur.point_id)
    elif role == ROLE_RESP_QUARTIER and acteur and acteur.quartier_id:
        query = query.filter(Commande.client_id.in_(
            session.query(Client.id).filter(Client.quartier_id == acteur.quartier_id)))
    elif role == ROLE_RESP_COMMUNE and acteur and acteur.commune_id:
        query = query.filter(Commande.point_id.in_(
            session.query(PointDeVente.id).filter(
                PointDeVente.commune_id == acteur.commune_id)))
    elif role == ROLE_GERANT and acteur and acteur.departement_id:
        query = query.filter(Commande.point_id.in_(
            session.query(PointDeVente.id).filter(
                PointDeVente.departement_id == acteur.departement_id)))
    if statut:
        query = query.filter(Commande.statut == statut)
    if limite:
        query = query.limit(limite)
    return query.all()


def obtenir_commande(session, commande_id: int) -> Optional[Commande]:
    return session.get(Commande, commande_id)


def _stock_point(session, point_id: int, produit_id: int) -> int:
    ligne = session.query(Inventaire).filter_by(
        point_id=point_id, produit_id=produit_id).first()
    return int(ligne.quantite) if ligne else 0


def changer_statut_commande(session, commande_id: int, cible: str,
                            acteur: Optional[Utilisateur]) -> ServiceResult:
    """Traite une commande : validation, déstockage, retrait."""
    commande = session.get(Commande, commande_id)
    if commande is None:
        return ServiceResult(False, "Commande introuvable")
    if not transition_autorisee(commande.statut, cible):
        return ServiceResult(
            False,
            f"Transition impossible : {statut_commande_libelle(commande.statut)} → "
            f"{statut_commande_libelle(cible)}",
            erreur_code="TRANSITION")

    role = _role(acteur)
    if cible == "retiree":
        if role == ROLE_CLIENT and commande.client.user_id != acteur.id:
            return ServiceResult(False, "Droit refusé", erreur_code="DROIT_REFUSE")
        if role not in (ROLE_CLIENT, ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN,
                        ROLE_RH, ROLE_GERANT, ROLE_RESP_COMMUNE,
                        ROLE_RESP_QUARTIER, ROLE_RESPONSABLE):
            return ServiceResult(False, "Droit refusé", erreur_code="DROIT_REFUSE")
    else:
        if role not in (ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH,
                        ROLE_GERANT, ROLE_RESP_COMMUNE, ROLE_RESP_QUARTIER,
                        ROLE_RESPONSABLE):
            return ServiceResult(False, "Droit refusé", erreur_code="DROIT_REFUSE")

    if cible == "prete":
        # Vérifie puis déstocke depuis le point ; complète depuis le stock global.
        for ligne in commande.lignes:
            stock = _stock_point(session, commande.point_id, ligne.produit_id)
            if stock < ligne.quantite:
                manque = ligne.quantite - stock
                produit = session.get(Produit, ligne.produit_id)
                if produit is None or produit.stock_global < manque:
                    return ServiceResult(
                        False,
                        f"Stock insuffisant pour {ligne.produit.nom} "
                        f"({stock} au point, {produit.stock_global if produit else 0} "
                        f"en réserve)",
                        erreur_code="STOCK_INSUFFISANT")
                produit.stock_global -= manque
                inventaire = session.query(Inventaire).filter_by(
                    point_id=commande.point_id,
                    produit_id=ligne.produit_id).first()
                if inventaire is None:
                    inventaire = Inventaire(point_id=commande.point_id,
                                            produit_id=ligne.produit_id, quantite=0)
                    session.add(inventaire)
                inventaire.quantite += manque
                stock += manque
            inventaire = session.query(Inventaire).filter_by(
                point_id=commande.point_id, produit_id=ligne.produit_id).first()
            inventaire.quantite -= ligne.quantite
        commande.prete_par = acteur.id if acteur else None

    if cible == "retiree":
        # La vente est constatée et les liquidités encaissées.
        compte = get_compte(session)
        for ligne in commande.lignes:
            session.add(Vente(point_id=commande.point_id,
                              produit_id=ligne.produit_id,
                              client_id=commande.client_id,
                              quantite=ligne.quantite,
                              montant=ligne.montant,
                              date_vente=date.today(),
                              enregistre_par=acteur.id if acteur else None))
        compte.liquidites = int(compte.liquidites) + int(commande.montant)
        commande.retiree_par = acteur.id if acteur else None
        commande.date_retrait = datetime.utcnow()

    if cible == "validee":
        commande.validee_par = acteur.id if acteur else None
        commande.date_validation = datetime.utcnow()

    commande.statut = cible
    session.commit()

    try:
        from ..infra.events import publier_evenement
        publier_evenement("commande.statut", {
            "commande_id": commande.id,
            "statut": cible,
            "montant": commande.montant,
            "client_id": commande.client_id,
        })
    except Exception:  # pragma: no cover - le bus ne bloque jamais le métier
        pass

    return ServiceResult(True,
                         f"Commande #{commande.id} : {statut_commande_libelle(cible)}",
                         data={"id": commande.id, "statut": cible})


# --- Factures fournisseurs et décomposition (readme_md.md §5) -------------

def creer_facture(session, fournisseur: str, reference: str,
                  lignes: List[Dict[str, Any]],
                  acteur: Optional[Utilisateur] = None,
                  date_facture: Optional[date] = None) -> ServiceResult:
    if _role(acteur) not in ROLES_STOCK:
        return ServiceResult(False, "Droit refusé : facturation réservée",
                             erreur_code="DROIT_REFUSE")
    if not (fournisseur or "").strip():
        return ServiceResult(False, "Le fournisseur est requis")
    if not lignes:
        return ServiceResult(False, "La facture doit contenir au moins une ligne")

    facture = FactureFournisseur(
        fournisseur=fournisseur.strip(),
        reference=(reference or "").strip(),
        date_facture=date_facture or date.today(),
        montant_total=0,
        cree_par=acteur.id if acteur else None,
    )
    session.add(facture)
    session.flush()

    total = 0
    for ligne in lignes:
        try:
            cout_total = int(ligne.get("cout_total") or 0)
            nombre_colis = int(ligne.get("nombre_colis") or 0)
            contenu = float(ligne.get("contenu_par_colis") or 0)
        except (TypeError, ValueError):
            session.rollback()
            return ServiceResult(False, "Ligne de facture invalide")
        if cout_total < 0 or nombre_colis <= 0 or contenu <= 0:
            session.rollback()
            return ServiceResult(False, "Le coût, le nombre de colis et le contenu "
                                        "doivent être positifs")

        designation = (ligne.get("designation") or "").strip()
        produit = None
        produit_id = ligne.get("produit_id")
        if produit_id:
            produit = session.get(Produit, int(produit_id))
        if produit is not None and not designation:
            designation = produit.nom
        if not designation:
            session.rollback()
            return ServiceResult(False, "La désignation est requise")

        decomposition = decomposer_lot(
            cout_total=cout_total,
            nombre_colis=nombre_colis,
            contenu_par_colis=contenu,
            unite_base=ligne.get("unite_base") or "pièce",
            marge_pct=float(ligne.get("marge_pct") or 0),
            prix_vente_force=ligne.get("prix_vente_force"),
        )

        if produit is None:
            produit = Produit(
                nom=designation,
                categorie=(ligne.get("categorie") or "denrée").strip(),
                fournisseur=fournisseur.strip(),
                unite_base=decomposition["unite_base"],
                contenu_unitaire=contenu,
            )
            session.add(produit)
            session.flush()
        else:
            produit.fournisseur = fournisseur.strip()
            produit.unite_base = decomposition["unite_base"]
            produit.contenu_unitaire = contenu

        produit.prix_unitaire_achat = decomposition["prix_unitaire_achat"]
        produit.prix_unitaire_vente = decomposition["prix_unitaire_vente"]
        produit.prix_achat = int(round(
            decomposition["prix_unitaire_achat"] * contenu))
        produit.prix_vente = int(round(
            decomposition["prix_unitaire_vente"] * contenu))
        produit.stock_global = int(produit.stock_global or 0) + nombre_colis

        session.add(LigneFacture(
            facture_id=facture.id,
            produit_id=produit.id,
            designation=designation,
            conditionnement=(ligne.get("conditionnement") or
                             f"{nombre_colis} × {contenu:g} {decomposition['unite_base']}"),
            nombre_colis=nombre_colis,
            contenu_par_colis=contenu,
            unite_base=decomposition["unite_base"],
            cout_total=cout_total,
            quantite_base=decomposition["quantite_base"],
            prix_unitaire_achat=decomposition["prix_unitaire_achat"],
            prix_unitaire_vente=decomposition["prix_unitaire_vente"],
        ))
        total += cout_total

    facture.montant_total = total
    session.commit()

    try:
        from ..infra.events import publier_evenement
        publier_evenement("facture.fournisseur", {
            "facture_id": facture.id,
            "fournisseur": facture.fournisseur,
            "montant": facture.montant_total,
        })
    except Exception:  # pragma: no cover
        pass

    return ServiceResult(True, f"Facture {facture.reference or facture.id} enregistrée "
                               f"({total} F)", data={"id": facture.id, "total": total})


def lister_factures(session, acteur: Optional[Utilisateur] = None,
                    limite: Optional[int] = None) -> List[FactureFournisseur]:
    query = session.query(FactureFournisseur).order_by(
        FactureFournisseur.date_facture.desc(), FactureFournisseur.id.desc())
    if limite:
        query = query.limit(limite)
    return query.all()


def facture_detail(session, facture_id: int) -> Optional[FactureFournisseur]:
    return session.get(FactureFournisseur, facture_id)


# --- Comptabilité consolidée (readme_md.md §7) ----------------------------

def resume_comptabilite(session) -> Dict[str, Any]:
    situation = situation_actif(session)
    total_ventes = sum(v.montant for v in session.query(Vente).all())
    total_factures = sum(f.montant_total for f in
                         session.query(FactureFournisseur).all())
    commandes = session.query(Commande).all()
    return {
        **situation,
        "total_ventes": total_ventes,
        "total_factures": total_factures,
        "commandes_en_cours": sum(
            1 for c in commandes if c.statut in ("en_attente", "validee", "prete")),
        "commandes_retirees": sum(1 for c in commandes if c.statut == "retiree"),
        "valorisation_totale": situation["actif_global"],
        "formule": "trésorerie + encours des prêts + valeur des stocks",
    }


# --- Contexte pour l'assistant IA (readme_md.md §6) -----------------------

def contexte_catalogue(session, acteur: Optional[Utilisateur] = None) -> str:
    """Texte compact injecté dans le prompt de l'assistant."""
    lignes = []
    for point in lister_points(session, acteur):
        produits = inventaire_point(session, point.id)
        if not produits:
            continue
        detail = ", ".join(
            f"{ligne['produit'].nom} ({ligne['quantite']} en stock, "
            f"{ligne['produit'].prix_vente} F l'unité de vente, "
            f"{ligne['produit'].prix_unitaire_vente or ligne['produit'].prix_vente} F "
            f"le {ligne['produit'].unite_base})"
            for ligne in produits
        )
        lignes.append(f"Point {point.nom} : {detail}")
    if not lignes:
        return "Aucun produit disponible pour le moment."
    return "\n".join(lignes)

# --- Notifications / audit / caisse / commerçants / téléphone --------------

def creer_notification(session, titre: str, message: str, type: str = "info",
                       user_id: Optional[int] = None,
                       client_id: Optional[int] = None):
    notif = Notification(titre=titre, message=message, type=type,
                         user_id=user_id, client_id=client_id)
    session.add(notif)
    session.commit()
    return notif


def lister_notifications(session, acteur: Optional[Utilisateur] = None,
                         limite: int = 50):
    q = session.query(Notification).order_by(Notification.created_at.desc())
    role = _role(acteur)
    if role == ROLE_CLIENT:
        client = _client_pour_utilisateur(session, acteur)
        if client:
            q = q.filter((Notification.client_id == client.id) | (Notification.user_id == acteur.id))
        else:
            q = q.filter(Notification.user_id == acteur.id)
    elif role not in ROLES_GLOBAUX:
        q = q.filter(Notification.user_id == getattr(acteur, "id", None))
    return q.limit(limite).all()


def marquer_notification_lue(session, notification_id: int,
                             acteur: Optional[Utilisateur] = None):
    notif = session.get(Notification, notification_id)
    if not notif:
        return ServiceResult(False, "Notification introuvable")
    notif.lu = True
    session.commit()
    return ServiceResult(True, "Notification marquée comme lue", data={"id": notif.id})


def journaliser(session, action: str, acteur: Optional[Utilisateur] = None,
                entity_type: str = "", entity_id: str = "", details: str = "") -> None:
    try:
        session.add(AuditLog(user_id=getattr(acteur, "id", None), action=action,
                             entity_type=entity_type, entity_id=str(entity_id),
                             details=details[:1000]))
        session.commit()
    except Exception:
        session.rollback()


def lister_audit(session, limite: int = 100):
    return session.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(limite).all()


def lister_merchants(session):
    return session.query(Merchant).order_by(Merchant.created_at.desc()).all()


def creer_merchant(session, nom: str, type_commercant: str, contact: str = "",
                   telephone: str = "", adresse: str = "",
                   point_id: Optional[int] = None,
                   plafond_credit: int = 0,
                   acteur: Optional[Utilisateur] = None):
    if not nom or not nom.strip():
        return ServiceResult(False, "Nom requis")
    if type_commercant not in ("revendeur_direct", "transformateur"):
        return ServiceResult(False, "Type commerçant invalide")
    merchant = Merchant(nom=nom.strip(), type_commercant=type_commercant,
                        contact=contact.strip(), telephone=telephone.strip(),
                        adresse=adresse.strip(), point_id=point_id,
                        plafond_credit=max(0, int(plafond_credit or 0)))
    session.add(merchant)
    session.commit()
    journaliser(session, "merchant.create", acteur, "merchant", merchant.id, nom)
    return ServiceResult(True, "Commerçant créé", data={"id": merchant.id})


def ouvrir_caisse(session, point_id: int, ouverture_montant: int = 0,
                  acteur: Optional[Utilisateur] = None):
    point = session.get(PointDeVente, point_id)
    if not point:
        return ServiceResult(False, "Point introuvable")
    ouverte = session.query(CashSession).filter(
        CashSession.point_id == point_id, CashSession.statut == "ouverte").first()
    if ouverte:
        return ServiceResult(False, "Une caisse est déjà ouverte pour ce point")
    cs = CashSession(point_id=point_id, opened_by=getattr(acteur, "id", None),
                     ouverture_montant=max(0, int(ouverture_montant or 0)))
    session.add(cs)
    session.commit()
    journaliser(session, "cash.open", acteur, "cash_session", cs.id, f"point={point_id}")
    return ServiceResult(True, "Caisse ouverte", data={"id": cs.id})


def cloturer_caisse(session, session_id: int, cloture_montant: int = 0,
                    note: str = "", acteur: Optional[Utilisateur] = None):
    cs = session.get(CashSession, session_id)
    if not cs:
        return ServiceResult(False, "Session caisse introuvable")
    if cs.statut != "ouverte":
        return ServiceResult(False, "Cette caisse n'est pas ouverte")
    cs.statut = "cloturee"
    cs.cloture_montant = max(0, int(cloture_montant or 0))
    cs.closed_by = getattr(acteur, "id", None)
    cs.closed_at = datetime.utcnow()
    cs.note = (note or "").strip()
    session.commit()
    journaliser(session, "cash.close", acteur, "cash_session", cs.id)
    return ServiceResult(True, "Caisse clôturée", data={"id": cs.id})


def lister_caisses(session, acteur: Optional[Utilisateur] = None):
    q = session.query(CashSession).order_by(CashSession.opened_at.desc())
    role = _role(acteur)
    if role == ROLE_RESPONSABLE and acteur and acteur.point_id:
        q = q.filter(CashSession.point_id == acteur.point_id)
    return q.limit(100).all()


def demander_verification_telephone(session, client_id: int, telephone: str,
                                    acteur: Optional[Utilisateur] = None):
    client = session.get(Client, client_id)
    if not client:
        return ServiceResult(False, "Client introuvable")
    telephone = (telephone or "").strip()
    if not telephone:
        return ServiceResult(False, "Numéro de téléphone requis")
    code = f"{secrets.randbelow(1000000):06d}"
    pv = PhoneVerification(client_id=client.id, telephone=telephone, code=code,
                           expires_at=datetime.utcnow() + timedelta(minutes=10))
    session.add(pv)
    session.commit()
    journaliser(session, "phone.request", acteur, "client", client.id, telephone)
    return ServiceResult(True, "Code de vérification généré (démo).", data={"code": code, "id": pv.id})


def verifier_telephone(session, client_id: int, code: str,
                       acteur: Optional[Utilisateur] = None):
    pv = session.query(PhoneVerification).filter(
        PhoneVerification.client_id == client_id,
        PhoneVerification.verified_at.is_(None)
    ).order_by(PhoneVerification.created_at.desc()).first()
    if not pv:
        return ServiceResult(False, "Aucune vérification en attente")
    if pv.expires_at < datetime.utcnow():
        return ServiceResult(False, "Code expiré")
    pv.attempts += 1
    if pv.attempts > 5:
        session.commit()
        return ServiceResult(False, "Nombre maximal de tentatives atteint")
    if (code or "").strip() != pv.code:
        session.commit()
        return ServiceResult(False, "Code invalide")
    pv.verified_at = datetime.utcnow()
    client = session.get(Client, client_id)
    if client:
        client.telephone = pv.telephone
    session.commit()
    journaliser(session, "phone.verify", acteur, "client", client_id)
    return ServiceResult(True, "Téléphone vérifié", data={"client_id": client_id})


def lister_mouvements_stock(session, limite: int = 200) -> List[StockMovement]:
    return session.query(StockMovement).order_by(StockMovement.created_at.desc()).limit(limite).all()
