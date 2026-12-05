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

from ..domain.catalogue import (
    CATEGORIE_TRANSFORMATEUR,
    CATEGORIES_COMMERCIALES,
    libelle_categorie,
    normaliser_categorie,
    normaliser_unite,
    prix_pour_categorie,
    quantite_normalisee,
)
from ..domain.facturation import decomposer_lot, valeur_stock_ligne
from ..domain.hierarchie import (
    statut_commande_libelle,
    total_commande,
    transition_autorisee,
    valider_arborescence,
    verifier_disponibilites,
)
from ..domain.prets import (
    PLAFOND_ABSOLU,
    RETROGRADE_JOURS,
    ServiceResult,
    actif_global,
    calculer_date_echeance,
    demander_augmentation_plafond as demander_augmentation_plafond_domaine,
    evaluer_paiement_echeance,
    get_palier_info,
    normaliser_duree_pret,
    normaliser_plafond,
    palier_apres_retard,
    peut_emprunter,
    plafond_global,
    progression_palier,
    verifier_limite_globale,
)
from ..domain.comptabilite import (
    PLAN_COMPTABLE,
    libelle_compte,
    nature_compte,
    sens_compte,
    valider_lignes,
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
    ContratCommercant,
    DemandeAugmentation,
    Departement,
    EcritureComptable,
    FactureFournisseur,
    Fournisseur,
    HistoriquePrix,
    Inventaire,
    InventaireCommercant,
    LigneCommande,
    LigneEcriture,
    LigneFacture,
    LotAchat,
    Merchant,
    MiseADisposition,
    MouvementCaisse,
    Notification,
    OutboxEvent,
    Paiement,
    PaiementMobile,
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


# --- Outbox transactionnel (README §22) -----------------------------------

def publier_evenement(session, event_type: str, payload: dict,
                      idempotence_key: Optional[str] = None,
                      topic: str = "y-tioune.events") -> OutboxEvent:
    """Enregistre un événement dans l'outbox, dans la transaction courante.

    L'écriture est seulement ``flush``ée : elle est validée en même temps que
    l'opération métier. Un worker (``traiter_outbox``) publie ensuite vers le
    bus. La clé d'idempotence évite tout doublon.
    """
    import json as _json

    key = (idempotence_key or "").strip() or None
    if key:
        existant = (session.query(OutboxEvent)
                    .filter(OutboxEvent.idempotence_key == key).first())
        if existant is not None:
            return existant
    evt = OutboxEvent(
        topic=topic,
        event_type=event_type,
        payload=_json.dumps(payload or {}, ensure_ascii=False, default=str),
        idempotence_key=key,
    )
    session.add(evt)
    session.flush()
    return evt


def _notifier(session, titre: str, message: str, type: str = "info",
              user_id: Optional[int] = None,
              client_id: Optional[int] = None) -> Notification:
    """Ajoute une notification dans la transaction courante (sans commit).

    Utilisé par les flux métier pour rester atomique : la notification est
    validée avec l'opération qui la motive, puis l'outbox la relaie.
    """
    notif = Notification(titre=(titre or "")[:160], message=message or "",
                         type=type, user_id=user_id, client_id=client_id)
    session.add(notif)
    session.flush()
    publier_evenement(
        session, "notification.creee",
        {"notification_id": notif.id, "titre": notif.titre, "type": type,
         "user_id": user_id, "client_id": client_id},
        idempotence_key=f"notification:{notif.id}")
    return notif


def _utilisateurs_role(session, role: str, **filtres) -> List[Utilisateur]:
    query = session.query(Utilisateur).filter(Utilisateur.role == role)
    for champ, valeur in filtres.items():
        if valeur is not None:
            query = query.filter(getattr(Utilisateur, champ) == valeur)
    return query.all()


def traiter_outbox(session, limite: int = 50) -> Dict[str, int]:
    """Tente de publier les événements en attente vers Redpanda.

    En l'absence de broker, les événements restent ``pending`` sans perdre
    l'information : ils pourront être rejoués ultérieurement.
    """
    import json as _json

    bilan = {"publies": 0, "echecs": 0, "restants": 0}
    evenements = (session.query(OutboxEvent)
                  .filter(OutboxEvent.statut == "pending")
                  .order_by(OutboxEvent.id.asc()).limit(limite).all())
    for evt in evenements:
        evt.tentatives = int(evt.tentatives or 0) + 1
        try:
            from ..infra.events import publier_evenement as _publier
            publie = _publier(evt.event_type, _json.loads(evt.payload or "{}"))
            if not publie:
                raise RuntimeError("Bus indisponible")
            evt.statut = "publie"
            evt.published_at = datetime.utcnow()
            evt.derniere_erreur = ""
            bilan["publies"] += 1
        except Exception as exc:  # pragma: no cover - dépend du broker
            evt.derniere_erreur = str(exc)[:500]
            if evt.tentatives >= 10:
                evt.statut = "echec"
            bilan["echecs"] += 1
    session.commit()
    bilan["restants"] = (session.query(OutboxEvent)
                         .filter(OutboxEvent.statut == "pending").count())
    return bilan


# --- Comptabilité en partie double (README §16.5) -------------------------

def passer_ecriture(session, libelle: str, lignes: List[dict],
                    evenement: str = "", reference: str = "",
                    idempotence_key: Optional[str] = None,
                    acteur: Optional[Utilisateur] = None,
                    date_ecriture: Optional[date] = None) -> ServiceResult:
    """Enregistre une écriture immuable, équilibrée et idempotente.

    La fonction ne commite pas : l'écriture est validée avec l'opération
    métier qui la motive, ce qui garantit la cohérence transactionnelle.
    """
    key = (idempotence_key or "").strip() or None
    if key:
        existante = (session.query(EcritureComptable)
                     .filter(EcritureComptable.idempotence_key == key).first())
        if existante is not None:
            return ServiceResult(True, "Écriture déjà enregistrée",
                                 data={"id": existante.id, "deja": True})
    ok, message, total_debit, total_credit = valider_lignes(lignes)
    if not ok:
        return ServiceResult(False, message, erreur_code="ECRITURE_INVALIDE")
    ecriture = EcritureComptable(
        reference=(reference or "").strip()[:80],
        libelle=(libelle or "").strip()[:255],
        evenement=(evenement or "").strip()[:60],
        date_ecriture=date_ecriture or date.today(),
        idempotence_key=key,
        created_by=getattr(acteur, "id", None),
    )
    session.add(ecriture)
    session.flush()
    for ligne in lignes:
        session.add(LigneEcriture(
            ecriture_id=ecriture.id,
            compte_code=str(ligne.get("compte_code")).strip(),
            libelle=(ligne.get("libelle") or libelle or "").strip()[:255],
            debit=int(ligne.get("debit") or 0),
            credit=int(ligne.get("credit") or 0),
        ))
    publier_evenement(
        session, "comptabilite.ecriture",
        {"ecriture_id": ecriture.id, "reference": ecriture.reference,
         "evenement": ecriture.evenement, "debit": total_debit,
         "credit": total_credit},
        idempotence_key=f"compta:{key}" if key else None)
    return ServiceResult(True, "Écriture comptable enregistrée",
                         data={"id": ecriture.id, "debit": total_debit,
                               "credit": total_credit})


def balance_comptable(session) -> Dict[str, Any]:
    """Balance agrégée par compte (débit, crédit, solde)."""
    lignes = (session.query(
        LigneEcriture.compte_code,
        func.coalesce(func.sum(LigneEcriture.debit), 0),
        func.coalesce(func.sum(LigneEcriture.credit), 0))
        .group_by(LigneEcriture.compte_code).all())
    comptes = []
    total_debit = total_credit = 0
    for code, debit, credit in lignes:
        debit = int(debit or 0)
        credit = int(credit or 0)
        total_debit += debit
        total_credit += credit
        comptes.append({
            "code": code,
            "libelle": libelle_compte(code),
            "nature": nature_compte(code),
            "sens": sens_compte(code),
            "debit": debit,
            "credit": credit,
            "solde": abs(debit - credit),
            "solde_signe": (debit - credit) if sens_compte(code) == "debit"
                            else (credit - debit),
        })
    comptes.sort(key=lambda c: c["code"])
    totaux_nature = {nature: 0 for nature in ("actif", "passif", "capitaux",
                                              "charge", "produit")}
    for compte in comptes:
        totaux_nature[compte["nature"]] += compte["solde_signe"]
    resultat = totaux_nature["produit"] - totaux_nature["charge"]
    return {
        "comptes": comptes,
        "total_debit": total_debit,
        "total_credit": total_credit,
        "equilibre": total_debit == total_credit,
        "totaux_nature": totaux_nature,
        "resultat": resultat,
        "plan": PLAN_COMPTABLE,
    }


def grand_livre(session, compte_code: Optional[str] = None,
                limite: int = 300) -> List[Dict[str, Any]]:
    query = (session.query(LigneEcriture, EcritureComptable)
             .join(EcritureComptable, LigneEcriture.ecriture_id == EcritureComptable.id))
    if compte_code:
        query = query.filter(LigneEcriture.compte_code == compte_code)
    lignes = (query.order_by(EcritureComptable.date_ecriture.asc(),
                             EcritureComptable.id.asc(), LigneEcriture.id.asc())
              .limit(limite).all())
    resultat = []
    for ligne, ecriture in lignes:
        resultat.append({
            "date": ecriture.date_ecriture,
            "reference": ecriture.reference,
            "libelle": ecriture.libelle or ligne.libelle,
            "evenement": ecriture.evenement,
            "compte_code": ligne.compte_code,
            "compte": libelle_compte(ligne.compte_code),
            "debit": ligne.debit,
            "credit": ligne.credit,
        })
    return resultat


# --- États de compte (README §3.4) ----------------------------------------

ETATS_COMPTE = ("pending_activation", "active_incomplete", "active",
                "suspended", "disabled", "closed")
ETATS_COMPTE_ACTIFS = ("active", "active_incomplete")

ETATS_COMPTE_LIBELLES = {
    "pending_activation": "En attente d'activation",
    "active_incomplete": "Actif — profil incomplet",
    "active": "Actif",
    "suspended": "Suspendu",
    "disabled": "Désactivé",
    "closed": "Clôturé",
}


def etat_compte(user: Optional[Utilisateur]) -> str:
    if user is None:
        return ""
    etat = getattr(user, "etat_compte", None) or ""
    if etat:
        return etat
    return "active" if getattr(user, "actif", False) else "disabled"


def changer_etat_compte(session, user_id: int, etat: str, motif: str = "",
                        acteur: Optional[Utilisateur] = None) -> ServiceResult:
    if etat not in ETATS_COMPTE:
        return ServiceResult(False, "État de compte inconnu", erreur_code="ETAT_INVALIDE")
    user = session.get(Utilisateur, user_id)
    if user is None:
        return ServiceResult(False, "Compte introuvable")
    if user.role == ROLE_DASH and etat not in ("active",):
        return ServiceResult(False, "Le compte système Dash ne peut pas être désactivé")
    user.etat_compte = etat
    user.motif_etat = (motif or "").strip()[:1000]
    user.actif = etat in ETATS_COMPTE_ACTIFS
    if etat == "pending_activation" and not user.activation_token:
        _generer_activation(user)
    publier_evenement(session, "identite.compte.etat",
                      {"user_id": user.id, "etat": etat, "motif": user.motif_etat},
                      idempotence_key=f"compte-etat:{user.id}:{etat}:{datetime.utcnow().isoformat()}")
    _notifier(session, "État du compte",
              f"Votre compte est désormais « {ETATS_COMPTE_LIBELLES.get(etat, etat)} »."
              + (f" Motif : {user.motif_etat}" if user.motif_etat else ""),
              type="compte", user_id=user.id)
    session.commit()
    journaliser(session, "compte.etat", acteur, "utilisateur", user.id,
                f"{etat} {motif}".strip())
    return ServiceResult(True, f"Compte passé à l'état « {ETATS_COMPTE_LIBELLES.get(etat, etat)} »",
                         data={"id": user.id, "etat": etat})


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
                      photo_profil: str = "",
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
                       photo_profil=(photo_profil or "").strip() or None,
                       point_id=point_id,
                       departement_id=departement_id,
                       commune_id=commune_id,
                       quartier_id=quartier_id,
                       created_by=acteur.id if acteur else None,
                       validation_statut=validation_statut,
                       etat_compte="pending_activation",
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
                   username: str = "", photo_profil: str = "") -> ServiceResult:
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
    if photo_profil and photo_profil.strip():
        user.photo_profil = photo_profil.strip()
    # Activation par lien email = validation de l'adresse et finalisation du compte.
    user.validation_statut = "valide"
    user.valide_le = datetime.utcnow()
    user.actif = True
    profil_complet = bool((user.nom or "").strip() and (user.prenom or "").strip()
                          and (user.telephone or "").strip()
                          and (user.username or "").strip())
    user.etat_compte = "active" if profil_complet else "active_incomplete"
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
            if getattr(user, "photo_profil", None):
                client.photo_profil = user.photo_profil
    _notifier(session, "Activation réussie",
              "Votre compte est désormais actif. Bienvenue sur Yessal-Gui !",
              type="compte", user_id=user.id)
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


def _reference_produit(nom: str) -> str:
    base = "".join(c for c in (nom or "").upper() if c.isalnum())[:10] or "PROD"
    return f"{base}-{secrets.token_hex(3).upper()}"


def creer_produit(session, nom: str, categorie: str = "denrée",
                  prix_achat: int = 0, prix_vente: int = 0,
                  stock_global: int = 0,
                  acteur: Optional[Utilisateur] = None,
                  prix_vente_transformateur: Optional[int] = None,
                  prix_vente_revendeur: Optional[int] = None,
                  unite_achat: str = "", unite_stock: str = "",
                  unite_vente: str = "", famille: str = "",
                  reference_interne: str = "", code_barres: str = "",
                  contenu_unitaire: float = 1.0) -> ServiceResult:
    """Crée une référence commerciale (README §4-§7).

    Chaque format vendu est une référence distincte rattachée à une famille.
    Trois tarifs sont conservés : direct, transformateur, revendeur direct.
    """
    if not _est_rh_ou_admin(acteur):
        return ServiceResult(False, "Seuls l'admin et les RH gèrent les produits",
                             erreur_code="DROIT_REFUSE")
    if not (nom or "").strip():
        return ServiceResult(False, "Le nom du produit est requis")
    prix_achat = int(prix_achat or 0)
    prix_vente = int(prix_vente or 0)
    if prix_achat < 0 or prix_vente < 0 or int(stock_global or 0) < 0:
        return ServiceResult(False, "Valeurs invalides")

    prix_direct = prix_vente
    prix_transfo = int(prix_vente_transformateur if prix_vente_transformateur is not None else prix_vente)
    prix_revendeur = int(prix_vente_revendeur if prix_vente_revendeur is not None else prix_vente)
    reference = (reference_interne or "").strip() or _reference_produit(nom)
    unite_stock = normaliser_unite(unite_stock or unite_vente or "pièce")
    produit = Produit(
        nom=nom.strip(), categorie=(categorie or "denrée").strip(),
        prix_achat=prix_achat, prix_vente=prix_direct,
        prix_vente_direct=prix_direct,
        prix_vente_transformateur=prix_transfo,
        prix_vente_revendeur=prix_revendeur,
        stock_global=int(stock_global or 0),
        unite_base=unite_stock,
        unite_achat=normaliser_unite(unite_achat or unite_stock),
        unite_stock=unite_stock,
        unite_vente=normaliser_unite(unite_vente or unite_stock),
        contenu_unitaire=float(contenu_unitaire or 1.0),
        famille=(famille or "").strip(),
        reference_interne=reference,
        code_qr=f"YT:{reference}",
        code_barres=(code_barres or "").strip(),
    )
    session.add(produit)
    session.flush()
    # Historique de prix initial (README §7.3).
    for categorie_prix, montant in (("direct", prix_direct),
                                    ("transformateur", prix_transfo),
                                    ("revendeur_direct", prix_revendeur)):
        session.add(HistoriquePrix(produit_id=produit.id,
                                   categorie_commerciale=categorie_prix,
                                   ancien_prix=0, nouveau_prix=montant,
                                   auteur_id=acteur.id if acteur else None,
                                   motif="Création produit"))
    session.commit()
    return ServiceResult(True, message="Produit créé", data={"id": produit.id})


def modifier_prix_produit(session, produit_id: int, categorie: str, nouveau_prix: int,
                          acteur: Optional[Utilisateur] = None,
                          motif: str = "") -> ServiceResult:
    """Modifie un tarif produit et conserve l'historique (README §7.3)."""
    if not _est_rh_ou_admin(acteur):
        return ServiceResult(False, "Droit refusé", erreur_code="DROIT_REFUSE")
    produit = session.get(Produit, produit_id)
    if produit is None:
        return ServiceResult(False, "Produit introuvable")
    nouveau_prix = int(nouveau_prix or 0)
    if nouveau_prix < 0:
        return ServiceResult(False, "Prix invalide")
    cat = normaliser_categorie(categorie)
    champ = {
        "transformateur": "prix_vente_transformateur",
        "revendeur_direct": "prix_vente_revendeur",
    }.get(cat, "prix_vente_direct")
    ancien = int(getattr(produit, champ) or 0)
    if ancien == nouveau_prix:
        return ServiceResult(True, "Prix inchangé", data={"produit_id": produit.id})
    setattr(produit, champ, nouveau_prix)
    if champ == "prix_vente_direct":
        produit.prix_vente = nouveau_prix
    session.add(HistoriquePrix(produit_id=produit.id, categorie_commerciale=cat,
                               ancien_prix=ancien, nouveau_prix=nouveau_prix,
                               auteur_id=acteur.id if acteur else None,
                               motif=(motif or "Modification tarif").strip()))
    session.commit()
    return ServiceResult(True, f"Tarif {libelle_categorie(cat)} mis à jour",
                         data={"produit_id": produit.id, "ancien": ancien,
                               "nouveau": nouveau_prix})


def lister_fournisseurs(session) -> List[Fournisseur]:
    return session.query(Fournisseur).order_by(Fournisseur.nom).all()


def creer_fournisseur(session, nom: str, contact: str = "", telephone: str = "",
                      adresse: str = "",
                      acteur: Optional[Utilisateur] = None) -> ServiceResult:
    if not _est_rh_ou_admin(acteur):
        return ServiceResult(False, "Droit refusé", erreur_code="DROIT_REFUSE")
    nom = (nom or "").strip()
    if not nom:
        return ServiceResult(False, "Le nom du fournisseur est requis")
    existant = session.query(Fournisseur).filter(func.lower(Fournisseur.nom) == nom.lower()).first()
    if existant:
        return ServiceResult(True, "Fournisseur existant", data={"id": existant.id})
    fournisseur = Fournisseur(nom=nom, contact=(contact or "").strip(),
                              telephone=(telephone or "").strip(),
                              adresse=(adresse or "").strip())
    session.add(fournisseur)
    session.commit()
    return ServiceResult(True, "Fournisseur créé", data={"id": fournisseur.id})


def inventorier_point(session, point_id: int, comptages: Dict[int, int],
                      acteur: Optional[Utilisateur] = None,
                      motif: str = "") -> ServiceResult:
    """Inventaire d'un point : crée des mouvements d'ajustement (README §8.4).

    ``comptages`` associe produit_id -> quantité physique comptée.
    """
    if not _est_responsable_ou_admin(acteur):
        return ServiceResult(False, "Droit refusé", erreur_code="DROIT_REFUSE")
    point = session.get(PointDeVente, point_id)
    if point is None:
        return ServiceResult(False, "Point introuvable")
    ecarts = []
    for produit_id, physique in comptages.items():
        ligne = session.query(Inventaire).filter_by(
            point_id=point_id, produit_id=int(produit_id)).first()
        theorique = int(ligne.quantite) if ligne else 0
        physique = int(physique)
        ecart = physique - theorique
        if ecart == 0:
            continue
        if ligne is None:
            ligne = Inventaire(point_id=point_id, produit_id=int(produit_id), quantite=0)
            session.add(ligne)
        ligne.quantite = physique
        session.add(StockMovement(
            produit_id=int(produit_id), quantite=ecart,
            unite=(ligne.produit.unite_base if ligne.produit else "unité"),
            destination_type="point", destination_id=point_id,
            type_mouvement="ajustement", reference=f"INV-{point_id}-{produit_id}",
            motif=(motif or "Ajustement inventaire"), statut="valide",
            auteur_id=acteur.id if acteur else None))
        ecarts.append({"produit_id": int(produit_id), "theorique": theorique,
                       "physique": physique, "ecart": ecart})
    session.commit()
    return ServiceResult(True, f"Inventaire enregistré ({len(ecarts)} écart(s))",
                         data={"ecarts": ecarts})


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
        palier=5000, compte_rds=0, bloque=False, valide=False,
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
                       created_by=acteur.id if acteur else None,
                       etat_compte="pending_activation")
    user.set_password(secrets.token_urlsafe(12))
    token = _generer_activation(user)
    user.actif = False
    session.add(user)
    session.flush()
    client.user_id = user.id
    _notifier(session, "Compte créé",
              "Votre compte client a été créé. Consultez votre e-mail pour "
              "l'activer et finaliser votre inscription.",
              type="compte", user_id=user.id, client_id=client.id)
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
                  quantite: int, acteur: Optional[Utilisateur],
                  duree_jours: int = 15) -> ServiceResult:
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

    try:
        duree_jours = normaliser_duree_pret(duree_jours)
    except ValueError as exc:
        return ServiceResult(False, str(exc), erreur_code="DUREE_INVALIDE")

    # Un responsable ne prête que dans son propre point.
    if _role(acteur) == ROLE_RESPONSABLE and acteur.point_id and acteur.point_id != point.id:
        return ServiceResult(False, "Ce point n'est pas le vôtre", erreur_code="DROIT_REFUSE")

    # Profil client / éligibilité.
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

    # Produit disponible dans le point.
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

    # Limite globale : prêts en cours + nouveau prêt <= actif / 5.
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
        duree_jours=duree_jours,
        date_echeance=calculer_date_echeance(aujourdhui, duree_jours),
        statut="en_cours",
        palier_initial=normaliser_plafond(client.palier),
        cree_par=acteur.id if acteur else None,
    )
    ligne.quantite -= quantite
    session.add(pret)
    session.flush()
    passer_ecriture(
        session, f"Prêt client {client.nom_complet}",
        [
            {"compte_code": "411", "libelle": f"Créance {client.nom_complet}",
             "debit": montant, "credit": 0},
            {"compte_code": "701", "libelle": f"Vente à crédit {produit.nom}",
             "debit": 0, "credit": montant},
        ],
        evenement="pret.accorde", reference=f"PRET-{pret.id}",
        idempotence_key=f"pret:{pret.id}", acteur=acteur)
    publier_evenement(session, "pret.accorde",
                      {"pret_id": pret.id, "client_id": client.id,
                       "montant": montant, "echeance": pret.date_echeance.isoformat()},
                      idempotence_key=f"pret-event:{pret.id}")
    if client.user_id:
        _notifier(session, "Prêt accordé",
                  f"Prêt #{pret.id} de {montant} F accordé. Échéance : "
                  f"{pret.date_echeance.strftime('%d/%m/%Y')}.",
                  type="pret", user_id=client.user_id, client_id=client.id)
    journaliser(session, "pret.accorder", acteur, "pret", pret.id,
                f"client={client.id} montant={montant} echeance={pret.date_echeance.isoformat()} duree={duree_jours}")
    session.commit()

    return ServiceResult(
        True,
        message="Prêt accordé",
        data={
            "pret_id": pret.id,
            "montant": montant,
            "duree_jours": duree_jours,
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
    evaluation = evaluer_paiement_echeance(pret.date_echeance, date_paiement)
    jours_ecoule = max(0, (date_paiement - pret.date_accord).days)

    paiement = Paiement(pret_id=pret.id, montant=montant,
                        date_paiement=date_paiement,
                        enregistre_par=acteur.id if acteur else None)
    session.add(paiement)
    session.flush()
    pret.montant_rembourse += montant

    compte = get_compte(session)
    compte.liquidites = int(compte.liquidites) + montant

    passer_ecriture(
        session, f"Remboursement prêt #{pret.id}",
        [
            {"compte_code": "571", "libelle": "Encaissement remboursement",
             "debit": montant, "credit": 0},
            {"compte_code": "411", "libelle": f"Créance client #{pret.client_id}",
             "debit": 0, "credit": montant},
        ],
        evenement="pret.rembourse", reference=f"PAY-{paiement.id}",
        idempotence_key=f"paiement-pret:{paiement.id}", acteur=acteur)
    publier_evenement(session, "pret.paiement",
                      {"pret_id": pret.id, "paiement_id": paiement.id,
                       "montant": montant},
                      idempotence_key=f"pret-paiement-event:{paiement.id}")

    client = pret.client
    promu = False
    nouveau_palier = normaliser_plafond(client.palier)
    nouveau_compte = int(client.compte_rds or 0)

    if pret.montant_restant <= 0:
        pret.statut = "solde"
        pret.date_solde = date_paiement
        resultat = progression_palier(nouveau_palier, nouveau_compte, evaluation["dans_delai"])
        client.palier = resultat["palier"]
        client.compte_rds = resultat["compte_rds"]
        promu = bool(resultat.get("eligible"))  # éligible à demander une augmentation
        nouveau_palier = client.palier
        nouveau_compte = client.compte_rds
        # Règle README §15.6: remboursement intégral avant blocage => régularisé,
        # conserve le plafond après rétrogradations (pas de restauration automatique).
        if client.palier >= 0:
            client.bloque = False
        message = ("Prêt soldé dans les délais." if evaluation["dans_delai"]
                   else "Prêt soldé hors délai (retard).")
        if resultat.get("eligible"):
            message += " Le client est éligible à demander une augmentation de 5 000 F (3 remboursements consécutifs ponctuels)."
    else:
        if evaluation["en_retard"]:
            pret.statut = "en_retard"
            client.compte_rds = 0
            nouveau_compte = 0
            message = "Paiement partiel enregistré (hors délai). Le crédit est en retard."
        else:
            pret.statut = "en_cours"
            message = "Paiement partiel enregistré dans les délais."

    journaliser(session, "pret.paiement", acteur, "pret", pret.id,
                f"montant={montant} restant={pret.montant_restant} statut={pret.statut} echeance={pret.date_echeance.isoformat()}")
    session.commit()
    return ServiceResult(True, message=message, data={
        "pret_id": pret.id,
        "montant_paye": montant,
        "montant_restant": pret.montant_restant,
        "jours_ecoules": jours_ecoule,
        "jours_retard": evaluation.get("jours_retard", 0),
        "dans_delai": evaluation["dans_delai"],
        "en_retard": evaluation["en_retard"],
        "statut": pret.statut,
        "eligible_augmentation": promu,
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
        client = pret.client
        ancien = client.palier
        cible = palier_apres_retard(
            pret.palier_initial,
            date_echeance=pret.date_echeance or calculer_date_echeance(pret.date_accord),
            aujourdhui=aujourdhui,
        )
        retard = int(cible.get("jours_retard") or 0)

        if cible["bloque"]:
            client.palier = -1
            client.bloque = True
            pret.statut = "bloque"
            if ancien != -1:
                bilan["bloques"] += 1
        elif cible["statut"] == "retard":
            if cible["palier"] < normaliser_plafond(ancien):
                client.palier = cible["palier"]
                bilan["retrogrades"] += 1
            else:
                client.palier = normaliser_plafond(ancien)
            client.bloque = False
            pret.statut = "en_retard"
        else:
            pret.statut = "en_cours"

        bilan["traites"] += 1
        if client.palier != ancien:
            bilan["details"].append({
                "pret_id": pret.id,
                "client": client.nom_complet,
                "ancien_palier": ancien,
                "nouveau_palier": client.palier,
                "jours_retard": retard,
            })

    journaliser(session, "systeme.mise_a_jour_etat", None, "systeme", "prets",
                f"traites={bilan['traites']} retrogrades={bilan['retrogrades']} bloques={bilan['bloques']}")
    session.commit()
    return bilan


def mettre_a_jour_etat_systeme(session, aujourdhui: Optional[date] = None) -> Dict[str, Any]:
    """Mise à jour globale de l'état du système.

    - Prêts : rétrogradation / blocage selon les échéances et délais
    - Comptes clients : palier, compteur RDS, statut bloqué synchronisés
    - Comptabilité : cohérence recalculable via situation_actif/resume_comptabilite

    Cette fonction est idempotente et peut être appelée périodiquement par le
    conteneur scheduler/processing.
    """
    bilan = traiter_retards(session, aujourdhui=aujourdhui)
    # S'assurer que les clients sans prêt actif bloquant ne restent pas marqués bloqués à tort
    # (les cas de réhabilitation explicite restent gérés par rehabiliter_client).
    situation = situation_actif(session)
    bilan["situation"] = {
        "actif_global": situation["actif_global"],
        "prets_en_cours": situation["prets_en_cours"],
        "liquidites": situation["liquidites"],
        "valeur_stock": situation["valeur_stock"],
    }
    return bilan


def demander_augmentation_plafond(session, client_id: int,
                                  acteur: Optional[Utilisateur]) -> ServiceResult:
    """Augmentation de plafond client direct (README §15.3).

    Le client doit demander ; l'administration valide. L'augmentation est de
    5 000 F et le compteur de trois remboursements repart de zéro.
    """
    if not _est_admin(acteur):
        return ServiceResult(False, "Validation réservée à l'administration", erreur_code="DROIT_REFUSE")
    client = session.get(Client, client_id)
    if not client:
        return ServiceResult(False, "Client introuvable")
    resultat = demander_augmentation_plafond_domaine(client.palier, client.compte_rds)
    if not resultat["ok"]:
        return ServiceResult(False, resultat["message"], erreur_code="AUGMENTATION_REFUSEE")
    ancien = normaliser_plafond(client.palier)
    client.palier = resultat["palier"]
    client.compte_rds = resultat["compte_rds"]
    journaliser(session, "client.augmentation_plafond", acteur, "client", client.id,
                f"{ancien} -> {client.palier} (3 reglements conformes)")
    session.commit()
    return ServiceResult(True, resultat["message"], data={
        "client_id": client.id, "ancien_plafond": ancien, "nouveau_plafond": client.palier})


def creer_demande_augmentation(session, client_id: int,
                               acteur: Optional[Utilisateur],
                               motif: str = "") -> ServiceResult:
    """Crée une demande d'augmentation de plafond (README §15.3).

    Le client (ou son agent) demande ; l'administration valide ensuite.
    """
    client = session.get(Client, client_id)
    if client is None:
        return ServiceResult(False, "Client introuvable")
    role = _role(acteur)
    if role == ROLE_CLIENT and client.user_id != (acteur.id if acteur else None):
        return ServiceResult(False, "Vous ne pouvez demander que pour vous",
                             erreur_code="DROIT_REFUSE")
    if role not in (ROLE_CLIENT, ROLE_AGENT, ROLE_DASH, ROLE_SUPER_ADMIN,
                    ROLE_ADMIN, ROLE_RH, ROLE_RESPONSABLE, ROLE_RESP_QUARTIER,
                    ROLE_RESP_COMMUNE, ROLE_GERANT):
        return ServiceResult(False, "Droit refusé", erreur_code="DROIT_REFUSE")
    if client.bloque or normaliser_plafond(client.palier) == -1:
        return ServiceResult(False, "Crédit bloqué : augmentation impossible")
    en_attente = (session.query(DemandeAugmentation)
                  .filter(DemandeAugmentation.client_id == client.id,
                          DemandeAugmentation.statut == "en_attente").first())
    if en_attente is not None:
        return ServiceResult(True, "Une demande est déjà en attente",
                             data={"demande_id": en_attente.id})
    simulation = demander_augmentation_plafond_domaine(client.palier, client.compte_rds)
    if not simulation["ok"]:
        return ServiceResult(False, simulation["message"],
                             erreur_code="AUGMENTATION_REFUSEE")
    demande = DemandeAugmentation(
        client_id=client.id,
        ancien_plafond=normaliser_plafond(client.palier),
        plafond_demande=simulation["palier"],
        statut="en_attente",
        motif=(motif or "").strip(),
        demandeur_id=acteur.id if acteur else None,
    )
    session.add(demande)
    journaliser(session, "client.demande_augmentation", acteur, "client", client.id,
                f"demande={demande.plafond_demande}")
    session.commit()
    return ServiceResult(True, "Demande d'augmentation enregistrée",
                         data={"demande_id": demande.id,
                               "plafond_demande": demande.plafond_demande})


def lister_demandes_augmentation(session, statut: Optional[str] = None):
    query = session.query(DemandeAugmentation).order_by(
        DemandeAugmentation.created_at.desc())
    if statut:
        query = query.filter(DemandeAugmentation.statut == statut)
    return query.all()


def valider_demande_augmentation(session, demande_id: int,
                                 acteur: Optional[Utilisateur],
                                 approuver: bool = True) -> ServiceResult:
    if not _est_admin(acteur):
        return ServiceResult(False, "Validation réservée à l'administration",
                             erreur_code="DROIT_REFUSE")
    demande = session.get(DemandeAugmentation, demande_id)
    if demande is None:
        return ServiceResult(False, "Demande introuvable")
    if demande.statut != "en_attente":
        return ServiceResult(False, "Cette demande a déjà été traitée")
    client = demande.client
    if client is None:
        return ServiceResult(False, "Client introuvable")
    if not approuver:
        demande.statut = "refusee"
        demande.valide_par = acteur.id if acteur else None
        demande.traite_at = datetime.utcnow()
        journaliser(session, "client.demande_refusee", acteur, "client", client.id,
                    f"demande={demande.id}")
        session.commit()
        return ServiceResult(True, "Demande refusée")
    resultat = demander_augmentation_plafond_domaine(client.palier, client.compte_rds)
    if not resultat["ok"]:
        return ServiceResult(False, resultat["message"], erreur_code="AUGMENTATION_REFUSEE")
    ancien = normaliser_plafond(client.palier)
    client.palier = resultat["palier"]
    client.compte_rds = resultat["compte_rds"]
    demande.statut = "validee"
    demande.valide_par = acteur.id if acteur else None
    demande.traite_at = datetime.utcnow()
    journaliser(session, "client.augmentation_plafond", acteur, "client", client.id,
                f"{ancien} -> {client.palier} (demande {demande.id})")
    session.commit()
    return ServiceResult(True, resultat["message"],
                         data={"client_id": client.id, "ancien_plafond": ancien,
                               "nouveau_plafond": client.palier})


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

    client.palier = 5000
    client.compte_rds = 0
    client.bloque = False
    journaliser(session, "client.rehabilitation", acteur, "client", client.id, "Retour au plafond initial 5000 F")
    session.commit()
    return ServiceResult(True, message="Client réhabilité : retour au plafond initial 5 000 F",
                         data={"client_id": client.id, "palier": 5000})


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
    vente = Vente(point_id=point.id, produit_id=produit.id,
                  client_id=client_id, quantite=quantite, montant=montant,
                  date_vente=date.today(),
                  enregistre_par=acteur.id if acteur else None)
    session.add(vente)
    session.flush()
    # Écriture comptable : encaissement caisse du point / vente.
    passer_ecriture(
        session, f"Vente {produit.nom} × {quantite}",
        [
            {"compte_code": "571", "libelle": f"Encaissement point {point.nom}",
             "debit": montant, "credit": 0},
            {"compte_code": "701", "libelle": f"Vente {produit.nom}",
             "debit": 0, "credit": montant},
        ],
        evenement="vente.enregistree", reference=f"VENTE-{vente.id}",
        idempotence_key=f"vente:{vente.id}", acteur=acteur)
    publier_evenement(session, "vente.enregistree",
                      {"vente_id": vente.id, "point_id": point.id,
                       "produit_id": produit.id, "quantite": quantite,
                       "montant": montant},
                      idempotence_key=f"vente-event:{vente.id}")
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
        "paiements_mobile": lister_paiements(session, acteur, limite=8),
        "paiements_en_attente": len([p for p in lister_paiements(session, acteur)
                                     if p.statut in ("initie", "en_attente", "verifie")]),
        "comptabilite": resume_comptabilite(session),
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

def _categorie_acteur(session, acteur: Optional[Utilisateur]) -> str:
    """Catégorie commerciale du compte courant (jamais choisie par le client)."""
    if acteur is None:
        return "direct"
    if getattr(acteur, "role", "") == ROLE_CLIENT:
        client = (session.query(Client)
                  .filter(Client.user_id == acteur.id).first())
        if client is not None:
            return normaliser_categorie(client.categorie_commerciale)
    return "direct"


def catalogue_client(session, acteur: Optional[Utilisateur] = None,
                     point_id: Optional[int] = None,
                     categorie_commerciale: Optional[str] = None) -> List[dict]:
    """Produits commandables, avec stock et tarif applicable au profil."""
    categorie = normaliser_categorie(categorie_commerciale) if categorie_commerciale \
        else _categorie_acteur(session, acteur)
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
                "prix_unitaire": prix_pour_categorie(produit, categorie),
                "prix_base": produit.prix_unitaire_vente or produit.prix_vente,
                "unite_base": produit.unite_base,
                "categorie_commerciale": categorie,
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
        # Tarif déterminé par le serveur selon la catégorie commerciale (README §7.2).
        # Le prix est figé sur la ligne au moment de la validation (§7.3).
        prix = prix_pour_categorie(produit, client.categorie_commerciale)
        montant = prix * quantite
        total += montant
        session.add(LigneCommande(commande_id=commande.id,
                                  produit_id=produit.id, quantite=quantite,
                                  prix_unitaire=prix, montant=montant))

    commande.montant = total
    _notifier(session, "Nouvelle commande",
              f"Commande #{commande.id} de {client.nom_complet} — {total} F à traiter.",
              type="commande", user_id=point.responsable_id)
    if client.user_id:
        _notifier(session, "Commande reçue",
                  f"Votre commande #{commande.id} ({total} F) a bien été reçue.",
                  type="commande", user_id=client.user_id, client_id=client.id)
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
                    session.flush()
                inventaire.quantite += manque
                session.add(StockMovement(
                    produit_id=ligne.produit_id, quantite=manque,
                    unite=(produit.unite_base or "unité"),
                    source_type="stock_general", destination_type="point",
                    destination_id=commande.point_id,
                    type_mouvement="transfert",
                    reference=f"CMD-{commande.id}",
                    motif="Complément stock commande", statut="valide",
                    auteur_id=acteur.id if acteur else None))
                stock += manque
            inventaire = session.query(Inventaire).filter_by(
                point_id=commande.point_id, produit_id=ligne.produit_id).first()
            inventaire.quantite -= ligne.quantite
            session.add(StockMovement(
                produit_id=ligne.produit_id, quantite=ligne.quantite,
                unite=(ligne.produit.unite_base if ligne.produit else "unité"),
                source_type="point", source_id=commande.point_id,
                destination_type="vente",
                type_mouvement="sortie_vente",
                reference=f"CMD-{commande.id}",
                motif="Préparation commande", statut="valide",
                auteur_id=acteur.id if acteur else None))
        commande.prete_par = acteur.id if acteur else None

    if cible == "retiree":
        # La vente est constatée ; seules les sommes non déjà payées entrent en caisse.
        reste_a_payer = max(0, int(commande.montant) - int(commande.montant_paye or 0))
        if reste_a_payer:
            compte = get_compte(session)
            compte.liquidites = int(compte.liquidites) + reste_a_payer
        for ligne in commande.lignes:
            session.add(Vente(point_id=commande.point_id,
                              produit_id=ligne.produit_id,
                              client_id=commande.client_id,
                              quantite=ligne.quantite,
                              montant=ligne.montant,
                              date_vente=date.today(),
                              enregistre_par=acteur.id if acteur else None))
        if reste_a_payer:
            passer_ecriture(
                session, f"Retrait commande #{commande.id}",
                [
                    {"compte_code": "571", "libelle": "Encaissement au retrait",
                     "debit": reste_a_payer, "credit": 0},
                    {"compte_code": "701", "libelle": f"Vente commande #{commande.id}",
                     "debit": 0, "credit": reste_a_payer},
                ],
                evenement="commande.retiree", reference=f"CMD-{commande.id}",
                idempotence_key=f"commande-retrait:{commande.id}", acteur=acteur)
        if int(commande.montant_paye or 0) >= int(commande.montant):
            commande.paiement_statut = "paye"
        elif int(commande.montant_paye or 0) > 0:
            commande.paiement_statut = "partiel"
        commande.retiree_par = acteur.id if acteur else None
        commande.date_retrait = datetime.utcnow()

    if cible == "validee":
        commande.validee_par = acteur.id if acteur else None
        commande.date_validation = datetime.utcnow()

    commande.statut = cible
    libelle = statut_commande_libelle(cible)
    if commande.client and commande.client.user_id:
        _notifier(session, "Commande mise à jour",
                  f"Votre commande #{commande.id} est désormais « {libelle} ».",
                  type="commande", user_id=commande.client.user_id,
                  client_id=commande.client_id)
    if commande.point and commande.point.responsable_id and cible in (
            "en_attente", "validee", "prete"):
        _notifier(session, "Commande à traiter",
                  f"Commande #{commande.id} — statut « {libelle} ».",
                  type="commande", user_id=commande.point.responsable_id)
    publier_evenement(
        session, "commande.statut",
        {"commande_id": commande.id, "statut": cible,
         "montant": commande.montant, "client_id": commande.client_id},
        idempotence_key=f"commande-statut:{commande.id}:{cible}")
    session.commit()

    return ServiceResult(True,
                         f"Commande #{commande.id} : {statut_commande_libelle(cible)}",
                         data={"id": commande.id, "statut": cible})


# --- Factures fournisseurs et décomposition (readme_md.md §5) -------------

def creer_facture(session, fournisseur: str, reference: str,
                  lignes: List[Dict[str, Any]],
                  acteur: Optional[Utilisateur] = None,
                  date_facture: Optional[date] = None,
                  fournisseur_id: Optional[int] = None,
                  cle_idempotence: str = "",
                  frais: int = 0) -> ServiceResult:
    """Enregistre une facture d'achat et alimente le stock (README §6).

    - conserve l'historique des coûts via les lots (aucun écrasement silencieux) ;
    - crée un mouvement de stock d'entrée par ligne ;
    - calcule la quantité normalisée dans l'unité de stock ;
    - garantit l'idempotence par référence/clé unique.
    """
    if _role(acteur) not in ROLES_STOCK:
        return ServiceResult(False, "Droit refusé : facturation réservée",
                             erreur_code="DROIT_REFUSE")
    if not (fournisseur or "").strip():
        return ServiceResult(False, "Le fournisseur est requis")
    if not lignes:
        return ServiceResult(False, "La facture doit contenir au moins une ligne")

    reference = (reference or "").strip()
    cle = (cle_idempotence or "").strip()
    if not cle and reference:
        cle = f"{fournisseur.strip().lower()}:{reference.lower()}"
    if cle:
        deja = (session.query(FactureFournisseur)
                .filter(FactureFournisseur.cle_idempotence == cle).first())
        if deja is not None:
            return ServiceResult(True,
                                 f"Facture {deja.reference or deja.id} déjà enregistrée",
                                 data={"id": deja.id, "total": deja.montant_total,
                                       "idempotent": True})

    # Fournisseur : entité dédiée si possible (README §6.2).
    fournisseur_obj = None
    if fournisseur_id:
        fournisseur_obj = session.get(Fournisseur, int(fournisseur_id))
    if fournisseur_obj is None:
        fournisseur_obj = (session.query(Fournisseur)
                           .filter(func.lower(Fournisseur.nom) == fournisseur.strip().lower())
                           .first())
    if fournisseur_obj is None:
        fournisseur_obj = Fournisseur(nom=fournisseur.strip())
        session.add(fournisseur_obj)
        session.flush()

    facture = FactureFournisseur(
        fournisseur=fournisseur.strip(),
        fournisseur_id=fournisseur_obj.id,
        reference=reference,
        date_facture=date_facture or date.today(),
        montant_total=0,
        frais=int(frais or 0),
        cle_idempotence=cle,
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

        unite_base = (ligne.get("unite_base") or
                      (produit.unite_stock if produit else "") or "pièce")
        decomposition = decomposer_lot(
            cout_total=cout_total,
            nombre_colis=nombre_colis,
            contenu_par_colis=contenu,
            unite_base=unite_base,
            marge_pct=float(ligne.get("marge_pct") or 0),
            prix_vente_force=ligne.get("prix_vente_force"),
        )
        try:
            quantite_base = quantite_normalisee(
                nombre_colis, contenu,
                unite_source=ligne.get("unite_achat") or unite_base,
                unite_stock=unite_base)
        except ValueError as exc:
            session.rollback()
            return ServiceResult(False, str(exc))

        prix_direct = int(ligne.get("prix_vente_direct") or decomposition["prix_unitaire_vente"])
        prix_transfo = int(ligne.get("prix_vente_transformateur") or prix_direct)
        prix_revendeur = int(ligne.get("prix_vente_revendeur") or prix_direct)

        if produit is None:
            produit = Produit(
                nom=designation,
                categorie=(ligne.get("categorie") or "denrée").strip(),
                fournisseur=fournisseur.strip(),
                unite_base=unite_base,
                unite_stock=unite_base,
                unite_achat=unite_base,
                unite_vente=unite_base,
                contenu_unitaire=contenu,
                reference_interne=_reference_produit(designation),
                code_qr="",
                prix_vente_direct=prix_direct,
                prix_vente_transformateur=prix_transfo,
                prix_vente_revendeur=prix_revendeur,
            )
            session.add(produit)
            session.flush()
            produit.code_qr = f"YT:{produit.reference_interne}"
        else:
            # On ne réécrit pas l'historique : le dernier fournisseur est mémorisé
            # mais les coûts restent portés par les lots.
            produit.fournisseur = fournisseur.strip()
            if not produit.unite_stock:
                produit.unite_stock = unite_base
                produit.unite_base = unite_base
            if int(produit.prix_unitaire_achat or 0) == 0:
                produit.prix_unitaire_achat = decomposition["prix_unitaire_achat"]
            if int(produit.prix_vente_direct or 0) == 0:
                produit.prix_vente_direct = prix_direct
                produit.prix_vente = prix_direct
            if int(produit.prix_vente_transformateur or 0) == 0:
                produit.prix_vente_transformateur = prix_transfo
            if int(produit.prix_vente_revendeur or 0) == 0:
                produit.prix_vente_revendeur = prix_revendeur

        # Coût moyen de référence (information, pas écrasement d'historique).
        produit.prix_achat = int(round(decomposition["prix_unitaire_achat"]))
        produit.prix_unitaire_vente = int(round(decomposition["prix_unitaire_vente"]))

        # Alimentation du stock dans l'unité de référence, pas en colis.
        produit.stock_global = int(produit.stock_global or 0) + int(round(quantite_base))

        lot_ref = (ligne.get("reference_lot") or
                   (f"{reference}-{produit.id}" if reference else f"LOT-{facture.id}-{produit.id}"))
        session.add(LotAchat(
            facture_id=facture.id,
            produit_id=produit.id,
            reference=lot_ref,
            fournisseur=fournisseur.strip(),
            conditionnement=(ligne.get("conditionnement") or
                             f"{nombre_colis} × {contenu:g} {unite_base}"),
            nombre_colis=nombre_colis,
            contenu_par_colis=contenu,
            quantite_base=quantite_base,
            cout_total=cout_total,
            prix_unitaire_achat=decomposition["prix_unitaire_achat"],
        ))
        session.add(LigneFacture(
            facture_id=facture.id,
            produit_id=produit.id,
            designation=designation,
            conditionnement=(ligne.get("conditionnement") or
                             f"{nombre_colis} × {contenu:g} {unite_base}"),
            nombre_colis=nombre_colis,
            contenu_par_colis=contenu,
            unite_base=unite_base,
            cout_total=cout_total,
            quantite_base=quantite_base,
            reference_lot=lot_ref,
            prix_unitaire_achat=decomposition["prix_unitaire_achat"],
            prix_unitaire_vente=decomposition["prix_unitaire_vente"],
            prix_vente_direct=prix_direct,
            prix_vente_transformateur=prix_transfo,
            prix_vente_revendeur=prix_revendeur,
        ))
        # Mouvement d'entrée fournisseur (README §6.5 / §8.2).
        session.add(StockMovement(
            produit_id=produit.id, quantite=int(round(quantite_base)),
            unite=unite_base,
            source_type="fournisseur", source_id=fournisseur_obj.id,
            destination_type="stock_general",
            type_mouvement="entree_fournisseur",
            reference=f"FACT-{facture.id}",
            lot=lot_ref,
            motif=f"Achat {fournisseur.strip()}",
            statut="valide",
            auteur_id=acteur.id if acteur else None,
        ))
        total += cout_total

    facture.montant_total = total + int(frais or 0)
    passer_ecriture(
        session, f"Facture d'achat {facture.reference or facture.id}",
        [
            {"compte_code": "211", "libelle": f"Stock {fournisseur.strip()}",
             "debit": facture.montant_total, "credit": 0},
            {"compte_code": "401", "libelle": f"Fournisseur {fournisseur.strip()}",
             "debit": 0, "credit": facture.montant_total},
        ],
        evenement="facture.validee", reference=f"FACT-{facture.id}",
        idempotence_key=f"facture:{facture.id}", acteur=acteur)
    publier_evenement(session, "facture.fournisseur",
                      {"facture_id": facture.id,
                       "fournisseur": fournisseur.strip(),
                       "montant": facture.montant_total},
                      idempotence_key=f"facture-event:{facture.id}")
    journaliser(session, "facture.creer", acteur, "facture", facture.id,
                f"fournisseur={fournisseur.strip()} total={facture.montant_total}")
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
                               f"({facture.montant_total} F)",
                         data={"id": facture.id, "total": facture.montant_total})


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
    balance = balance_comptable(session)
    paiements = session.query(PaiementMobile).all()
    return {
        **situation,
        "total_ventes": total_ventes,
        "total_factures": total_factures,
        "commandes_en_cours": sum(
            1 for c in commandes if c.statut in ("en_attente", "validee", "prete")),
        "commandes_retirees": sum(1 for c in commandes if c.statut == "retiree"),
        "valorisation_totale": situation["actif_global"],
        "formule": "trésorerie + encours des prêts + valeur des stocks",
        "balance": balance,
        "resultat_comptable": balance["resultat"],
        "paiements_mobile_total": sum(
            int(p.montant) for p in paiements if p.statut == "confirme"),
        "paiements_en_attente": sum(
            1 for p in paiements if p.statut in ("initie", "en_attente", "verifie")),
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

# --- Notifications / audit / caisse / commerçants / paiements / téléphone ---

def _destinataire_email(session, notif) -> str:
    if notif.user_id:
        user = session.get(Utilisateur, notif.user_id)
        return (getattr(user, "email", "") or "") if user else ""
    if notif.client_id:
        client = session.get(Client, notif.client_id)
        if client and client.user_id:
            user = session.get(Utilisateur, client.user_id)
            return (getattr(user, "email", "") or "") if user else ""
    return ""


def creer_notification(session, titre: str, message: str, type: str = "info",
                       user_id: Optional[int] = None,
                       client_id: Optional[int] = None,
                       envoyer_mail: bool = False):
    notif = _notifier(session, titre, message, type, user_id, client_id)
    session.commit()
    if envoyer_mail:
        destinataire = _destinataire_email(session, notif)
        if destinataire:
            try:
                from ..infra.mail import envoyer_email
                envoyer_email(destinataire, titre, message)
            except Exception:  # pragma: no cover - ne bloque jamais le métier
                pass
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


# --- Paiements Wave / Orange Money (README §10) ---------------------------

MOYENS_PAIEMENT = ("wave", "orange_money", "especes")
MOYENS_PAIEMENT_LIBELLES = {
    "wave": "Wave",
    "orange_money": "Orange Money",
    "especes": "Espèces",
}
STATUTS_PAIEMENT = ("initie", "en_attente", "verifie", "confirme",
                    "refuse", "annule", "rembourse")
TRANSITIONS_PAIEMENT = {
    "initie": ("en_attente", "verifie", "annule"),
    "en_attente": ("verifie", "confirme", "refuse", "annule"),
    "verifie": ("confirme", "refuse", "annule"),
    "confirme": ("rembourse",),
    "refuse": (),
    "annule": (),
    "rembourse": (),
}
STATUTS_PAIEMENT_LIBELLES = {
    "initie": "Initié",
    "en_attente": "En attente",
    "verifie": "En vérification",
    "confirme": "Confirmé",
    "refuse": "Refusé",
    "annule": "Annulé",
    "rembourse": "Remboursé",
}


def _reference_paiement(moyen: str) -> str:
    prefix = {"wave": "WAVE", "orange_money": "OM", "especes": "ESP"}.get(moyen, "PAY")
    return f"{prefix}-{datetime.utcnow():%Y%m%d%H%M%S}-{secrets.token_hex(3).upper()}"


def _transition_paiement_ok(actuel: str, cible: str) -> bool:
    return cible in TRANSITIONS_PAIEMENT.get(actuel, ())


def initier_paiement(session, montant: int = 0, moyen: str = "wave",
                     telephone: str = "", point_id: Optional[int] = None,
                     commande_id: Optional[int] = None,
                     vente_id: Optional[int] = None,
                     client_id: Optional[int] = None,
                     acteur: Optional[Utilisateur] = None,
                     idempotence_key: str = "",
                     note: str = "") -> ServiceResult:
    """Initie un paiement mobile. Idempotent via ``idempotence_key``."""
    moyen = (moyen or "wave").strip().lower()
    if moyen not in MOYENS_PAIEMENT:
        return ServiceResult(False, "Moyen de paiement invalide", erreur_code="MOYEN_INVALIDE")
    key = (idempotence_key or "").strip() or None
    if key:
        existant = (session.query(PaiementMobile)
                    .filter(PaiementMobile.idempotence_key == key).first())
        if existant:
            return ServiceResult(True, "Paiement déjà initié (idempotent)",
                                 data={"id": existant.id,
                                       "reference": existant.reference,
                                       "statut": existant.statut,
                                       "deja": True})
    commande = session.get(Commande, commande_id) if commande_id else None
    if commande_id and commande is None:
        return ServiceResult(False, "Commande introuvable")
    if commande:
        if commande.statut in ("retiree", "annulee"):
            return ServiceResult(False, "Cette commande ne peut plus être payée")
        point_id = point_id or commande.point_id
        client_id = client_id or commande.client_id
        if not montant:
            montant = max(0, int(commande.montant or 0) - int(commande.montant_paye or 0))
    try:
        montant = int(montant or 0)
    except (TypeError, ValueError):
        return ServiceResult(False, "Montant invalide")
    if montant <= 0:
        return ServiceResult(False, "Le montant doit être supérieur à zéro")
    if moyen != "especes" and not (telephone or "").strip():
        return ServiceResult(False, "Le numéro de téléphone est requis pour ce moyen")

    paiement = PaiementMobile(
        reference=_reference_paiement(moyen), moyen=moyen,
        telephone=(telephone or "").strip(), montant=montant,
        statut="en_attente", commande_id=commande_id, vente_id=vente_id,
        client_id=client_id, point_id=point_id,
        initie_par=getattr(acteur, "id", None),
        idempotence_key=key, note=(note or "").strip())
    session.add(paiement)
    session.flush()
    if commande:
        commande.paiement_statut = "en_attente"
    publier_evenement(
        session, "paiement.initie",
        {"paiement_id": paiement.id, "reference": paiement.reference,
         "montant": montant, "moyen": moyen, "commande_id": commande_id},
        idempotence_key=f"paiement-init:{paiement.id}")
    session.commit()
    return ServiceResult(True, "Paiement initié — en attente de confirmation",
                         data={"id": paiement.id,
                               "reference": paiement.reference,
                               "statut": paiement.statut,
                               "montant": montant})


def _appliquer_paiement_confirme(session, paiement: PaiementMobile,
                                 acteur: Optional[Utilisateur]) -> None:
    """Effets métier et comptables d'un paiement confirmé (idempotent)."""
    commande = paiement.commande
    if commande is not None:
        deja = int(commande.montant_paye or 0)
        commande.montant_paye = min(int(commande.montant or 0), deja + int(paiement.montant))
        if commande.montant_paye >= int(commande.montant or 0):
            commande.paiement_statut = "paye"
        else:
            commande.paiement_statut = "partiel"
    contrepartie = "701" if (paiement.commande_id or paiement.vente_id) else (
        "411" if paiement.client_id else "758")
    passer_ecriture(
        session, f"Paiement {MOYENS_PAIEMENT_LIBELLES.get(paiement.moyen, paiement.moyen)}",
        [
            {"compte_code": "531", "libelle": f"Encaissement {paiement.reference}",
             "debit": paiement.montant, "credit": 0},
            {"compte_code": contrepartie,
             "libelle": f"Contrepartie paiement {paiement.reference}",
             "debit": 0, "credit": paiement.montant},
        ],
        evenement="paiement.confirme", reference=paiement.reference,
        idempotence_key=f"paiement-mobile:{paiement.id}", acteur=acteur)


def verifier_paiement(session, paiement_id: int,
                      acteur: Optional[Utilisateur] = None) -> ServiceResult:
    paiement = session.get(PaiementMobile, paiement_id)
    if not paiement:
        return ServiceResult(False, "Paiement introuvable")
    if not _transition_paiement_ok(paiement.statut, "verifie"):
        return ServiceResult(False,
                             f"Transition impossible depuis « {paiement.statut} »")
    paiement.statut = "verifie"
    session.commit()
    return ServiceResult(True, "Paiement placé en vérification")


def confirmer_paiement(session, paiement_id: int,
                       reference_externe: str = "",
                       acteur: Optional[Utilisateur] = None) -> ServiceResult:
    paiement = session.get(PaiementMobile, paiement_id)
    if not paiement:
        return ServiceResult(False, "Paiement introuvable")
    if paiement.statut == "confirme":
        return ServiceResult(True, "Paiement déjà confirmé", data={"id": paiement.id})
    if not _transition_paiement_ok(paiement.statut, "confirme"):
        return ServiceResult(False,
                             f"Confirmation impossible depuis « {paiement.statut} »")
    paiement.statut = "confirme"
    paiement.date_confirmation = datetime.utcnow()
    paiement.confirme_par = getattr(acteur, "id", None)
    if reference_externe:
        paiement.reference_externe = reference_externe.strip()[:120]
    _appliquer_paiement_confirme(session, paiement, acteur)
    if paiement.client and paiement.client.user_id:
        _notifier(session, "Paiement confirmé",
                  f"Votre paiement {paiement.reference} de {paiement.montant} F est confirmé.",
                  type="paiement", user_id=paiement.client.user_id,
                  client_id=paiement.client_id)
    if paiement.commande and paiement.commande.point and paiement.commande.point.responsable_id:
        _notifier(session, "Paiement reçu",
                  f"Paiement {paiement.reference} de {paiement.montant} F confirmé.",
                  type="paiement", user_id=paiement.commande.point.responsable_id)
    publier_evenement(
        session, "paiement.confirme",
        {"paiement_id": paiement.id, "reference": paiement.reference,
         "montant": paiement.montant, "commande_id": paiement.commande_id},
        idempotence_key=f"paiement-confirme-event:{paiement.id}")
    session.commit()
    return ServiceResult(True, "Paiement confirmé",
                         data={"id": paiement.id, "statut": paiement.statut})


def refuser_paiement(session, paiement_id: int, motif: str = "",
                     acteur: Optional[Utilisateur] = None) -> ServiceResult:
    paiement = session.get(PaiementMobile, paiement_id)
    if not paiement:
        return ServiceResult(False, "Paiement introuvable")
    if not _transition_paiement_ok(paiement.statut, "refuse"):
        return ServiceResult(False,
                             f"Refus impossible depuis « {paiement.statut} »")
    paiement.statut = "refuse"
    paiement.note = ((paiement.note or "") + " " + (motif or "")).strip()
    if paiement.commande:
        paiement.commande.paiement_statut = "non_paye"
    session.commit()
    return ServiceResult(True, "Paiement refusé")


def annuler_paiement(session, paiement_id: int, motif: str = "",
                     acteur: Optional[Utilisateur] = None) -> ServiceResult:
    paiement = session.get(PaiementMobile, paiement_id)
    if not paiement:
        return ServiceResult(False, "Paiement introuvable")
    if not _transition_paiement_ok(paiement.statut, "annule"):
        return ServiceResult(False,
                             f"Annulation impossible depuis « {paiement.statut} »")
    paiement.statut = "annule"
    paiement.note = ((paiement.note or "") + " " + (motif or "")).strip()
    if paiement.commande and not paiement.commande.montant_paye:
        paiement.commande.paiement_statut = "non_paye"
    session.commit()
    return ServiceResult(True, "Paiement annulé")


def rembourser_paiement(session, paiement_id: int, motif: str = "",
                        acteur: Optional[Utilisateur] = None) -> ServiceResult:
    paiement = session.get(PaiementMobile, paiement_id)
    if not paiement:
        return ServiceResult(False, "Paiement introuvable")
    if not _transition_paiement_ok(paiement.statut, "rembourse"):
        return ServiceResult(False,
                             f"Remboursement impossible depuis « {paiement.statut} »")
    contrepartie = "701" if (paiement.commande_id or paiement.vente_id) else (
        "411" if paiement.client_id else "758")
    # Contre-passation : l'écriture d'origine reste immuable.
    passer_ecriture(
        session, f"Remboursement {paiement.reference}",
        [
            {"compte_code": contrepartie, "libelle": f"Annulation vente {paiement.reference}",
             "debit": paiement.montant, "credit": 0},
            {"compte_code": "531", "libelle": f"Remboursement {paiement.reference}",
             "debit": 0, "credit": paiement.montant},
        ],
        evenement="paiement.rembourse", reference=paiement.reference,
        idempotence_key=f"paiement-rembourse:{paiement.id}", acteur=acteur)
    paiement.statut = "rembourse"
    paiement.note = ((paiement.note or "") + " " + (motif or "")).strip()
    if paiement.commande:
        paiement.commande.montant_paye = max(
            0, int(paiement.commande.montant_paye or 0) - int(paiement.montant))
        paiement.commande.paiement_statut = (
            "rembourse" if paiement.commande.montant_paye == 0 else "partiel")
    publier_evenement(session, "paiement.rembourse",
                      {"paiement_id": paiement.id, "montant": paiement.montant},
                      idempotence_key=f"paiement-rembourse-event:{paiement.id}")
    session.commit()
    return ServiceResult(True, "Paiement remboursé")


def lister_paiements(session, acteur: Optional[Utilisateur] = None,
                     statut: Optional[str] = None, limite: int = 250):
    query = session.query(PaiementMobile).order_by(PaiementMobile.created_at.desc())
    role = _role(acteur)
    if role == ROLE_RESPONSABLE and acteur and acteur.point_id:
        query = query.filter(PaiementMobile.point_id == acteur.point_id)
    elif role == ROLE_RESP_QUARTIER and acteur and acteur.quartier_id:
        query = query.filter(PaiementMobile.point_id.in_(
            session.query(PointDeVente.id).filter(
                PointDeVente.quartier_id == acteur.quartier_id)))
    elif role == ROLE_RESP_COMMUNE and acteur and acteur.commune_id:
        query = query.filter(PaiementMobile.point_id.in_(
            session.query(PointDeVente.id).filter(
                PointDeVente.commune_id == acteur.commune_id)))
    elif role == ROLE_CLIENT and acteur:
        query = query.filter(PaiementMobile.client_id.in_(
            session.query(Client.id).filter(Client.user_id == acteur.id)))
    if statut:
        query = query.filter(PaiementMobile.statut == statut)
    return query.limit(limite).all()


# --- Journal et clôture de caisse (README §11) ----------------------------

def _recalculer_caisse(session, caisse: CashSession) -> int:
    mouvements = (session.query(MouvementCaisse)
                  .filter(MouvementCaisse.session_id == caisse.id).all())
    ventes = sum(int(m.montant) for m in mouvements if m.type_mouvement == "vente")
    paiements = sum(int(m.montant) for m in mouvements if m.type_mouvement == "paiement")
    remboursements = sum(int(m.montant) for m in mouvements
                         if m.type_mouvement == "remboursement")
    depenses = sum(int(m.montant) for m in mouvements if m.type_mouvement == "depense")
    ajustements = sum(int(m.montant) for m in mouvements if m.type_mouvement == "ajustement")
    caisse.ventes_total = ventes
    caisse.paiements_total = paiements
    caisse.remboursements_total = remboursements
    caisse.depenses_total = depenses
    caisse.montant_attendu = (int(caisse.ouverture_montant or 0) + ventes + paiements
                              + ajustements - remboursements - depenses)
    return caisse.montant_attendu


def ajouter_mouvement_caisse(session, session_id: int, type_mouvement: str,
                             montant: int, moyen: str = "especes",
                             reference: str = "", motif: str = "",
                             acteur: Optional[Utilisateur] = None) -> ServiceResult:
    caisse = session.get(CashSession, session_id)
    if not caisse:
        return ServiceResult(False, "Session de caisse introuvable")
    if caisse.statut != "ouverte":
        return ServiceResult(False, "La caisse n'est pas ouverte")
    if type_mouvement not in ("vente", "paiement", "remboursement", "depense",
                              "reversement", "ajustement"):
        return ServiceResult(False, "Type de mouvement de caisse invalide")
    try:
        montant = int(montant or 0)
    except (TypeError, ValueError):
        return ServiceResult(False, "Montant invalide")
    if montant <= 0:
        return ServiceResult(False, "Le montant doit être supérieur à zéro")
    mouvement = MouvementCaisse(
        session_id=caisse.id, type_mouvement=type_mouvement,
        moyen=(moyen or "especes").strip(), montant=montant,
        reference=(reference or "").strip()[:120],
        motif=(motif or "").strip(),
        auteur_id=getattr(acteur, "id", None))
    session.add(mouvement)
    session.flush()
    _recalculer_caisse(session, caisse)
    publier_evenement(session, "caisse.mouvement",
                      {"session_id": caisse.id, "type": type_mouvement,
                       "montant": montant, "moyen": moyen},
                      idempotence_key=f"caisse-mouvement:{mouvement.id}")
    session.commit()
    return ServiceResult(True, "Mouvement de caisse enregistré",
                         data={"id": mouvement.id,
                               "attendu": caisse.montant_attendu})


def journal_caisse(session, session_id: int) -> Dict[str, Any]:
    caisse = session.get(CashSession, session_id)
    if not caisse:
        return {}
    mouvements = (session.query(MouvementCaisse)
                  .filter(MouvementCaisse.session_id == session_id)
                  .order_by(MouvementCaisse.created_at.asc(),
                            MouvementCaisse.id.asc()).all())
    _recalculer_caisse(session, caisse)
    session.commit()
    return {"caisse": caisse, "mouvements": mouvements}


def ouvrir_caisse(session, point_id: int, ouverture_montant: int = 0,
                  acteur: Optional[Utilisateur] = None,
                  compte_wave: str = "", compte_orange_money: str = ""):
    point = session.get(PointDeVente, point_id)
    if not point:
        return ServiceResult(False, "Point introuvable")
    ouverte = session.query(CashSession).filter(
        CashSession.point_id == point_id, CashSession.statut == "ouverte").first()
    if ouverte:
        return ServiceResult(False, "Une caisse est déjà ouverte pour ce point")
    if compte_wave:
        point.compte_wave = compte_wave.strip()[:120]
    if compte_orange_money:
        point.compte_orange_money = compte_orange_money.strip()[:120]
    cs = CashSession(point_id=point_id, opened_by=getattr(acteur, "id", None),
                     ouverture_montant=max(0, int(ouverture_montant or 0)),
                     montant_attendu=max(0, int(ouverture_montant or 0)))
    session.add(cs)
    session.flush()
    publier_evenement(session, "caisse.ouverte",
                      {"session_id": cs.id, "point_id": point_id,
                       "ouverture": cs.ouverture_montant},
                      idempotence_key=f"caisse-ouverte:{cs.id}")
    session.commit()
    journaliser(session, "cash.open", acteur, "cash_session", cs.id, f"point={point_id}")
    return ServiceResult(True, "Caisse ouverte", data={"id": cs.id,
                                                       "attendu": cs.montant_attendu})


def cloturer_caisse(session, session_id: int, cloture_montant: int = 0,
                    note: str = "", acteur: Optional[Utilisateur] = None,
                    montant_reverse: Optional[int] = None) -> ServiceResult:
    """Clôture avec calcul du montant attendu et de l'écart (README §11.3).

    ``cloture_montant`` représente le montant réellement reçu. Un écart non nul
    exige un commentaire : la journée n'est pas réputée correctement clôturée
    tant que l'écart n'est pas identifié.
    """
    cs = session.get(CashSession, session_id)
    if not cs:
        return ServiceResult(False, "Session caisse introuvable")
    if cs.statut != "ouverte":
        return ServiceResult(False, "Cette caisse n'est pas ouverte")
    try:
        recu = max(0, int(cloture_montant or 0))
    except (TypeError, ValueError):
        return ServiceResult(False, "Montant de clôture invalide")
    attendu = _recalculer_caisse(session, cs)
    ecart = recu - attendu
    note = (note or "").strip()
    if ecart != 0 and not note:
        session.rollback()
        return ServiceResult(
            False,
            f"Écart de {abs(ecart)} F constaté : un commentaire est requis pour clôturer.",
            erreur_code="ECART_NON_JUSTIFIE",
            data={"attendu": attendu, "recu": recu, "ecart": ecart})
    reverse = attendu if montant_reverse is None else max(0, int(montant_reverse or 0))
    cs.cloture_montant = recu
    cs.montant_recu = recu
    cs.montant_reverse = reverse
    cs.ecart = ecart
    cs.statut = "cloturee" if ecart == 0 else "ecart"
    cs.closed_by = getattr(acteur, "id", None)
    cs.closed_at = datetime.utcnow()
    cs.note = note
    # Reversement de la caisse du point vers la caisse siège.
    if reverse:
        passer_ecriture(
            session, f"Reversement caisse point #{cs.point_id}",
            [
                {"compte_code": "521", "libelle": "Caisse siège (reversement)",
                 "debit": reverse, "credit": 0},
                {"compte_code": "571", "libelle": f"Caisse point #{cs.point_id}",
                 "debit": 0, "credit": reverse},
            ],
            evenement="caisse.remise", reference=f"CAISSE-{cs.id}",
            idempotence_key=f"caisse-remise:{cs.id}", acteur=acteur)
    if ecart > 0:
        passer_ecriture(
            session, f"Écart de caisse positif #{cs.id}",
            [
                {"compte_code": "571", "libelle": "Écart positif",
                 "debit": ecart, "credit": 0},
                {"compte_code": "781", "libelle": "Produit — écart de caisse",
                 "debit": 0, "credit": ecart},
            ],
            evenement="caisse.ecart", reference=f"CAISSE-{cs.id}",
            idempotence_key=f"caisse-ecart:{cs.id}", acteur=acteur)
    elif ecart < 0:
        passer_ecriture(
            session, f"Écart de caisse négatif #{cs.id}",
            [
                {"compte_code": "658", "libelle": "Charge — manquant de caisse",
                 "debit": abs(ecart), "credit": 0},
                {"compte_code": "571", "libelle": "Écart négatif",
                 "debit": 0, "credit": abs(ecart)},
            ],
            evenement="caisse.ecart", reference=f"CAISSE-{cs.id}",
            idempotence_key=f"caisse-ecart:{cs.id}", acteur=acteur)
    publier_evenement(session, "caisse.cloturee",
                      {"session_id": cs.id, "attendu": attendu, "recu": recu,
                       "ecart": ecart, "statut": cs.statut},
                      idempotence_key=f"caisse-cloture:{cs.id}")
    if cs.point and cs.point.responsable_id:
        _notifier(session, "Caisse clôturée",
                  f"Caisse #{cs.id} : attendu {attendu} F, reçu {recu} F, "
                  f"écart {ecart} F.",
                  type="caisse", user_id=cs.point.responsable_id)
    if ecart and cs.point and cs.point.quartier_id:
        for resp in _utilisateurs_role(session, ROLE_RESP_QUARTIER,
                                       quartier_id=cs.point.quartier_id):
            _notifier(session, "Écart de caisse",
                      f"Écart de {ecart} F constaté à la clôture de la caisse "
                      f"#{cs.id} ({cs.point.nom}).",
                      type="caisse", user_id=resp.id)
    session.commit()
    journaliser(session, "cash.close", acteur, "cash_session", cs.id,
                f"attendu={attendu} recu={recu} ecart={ecart}")
    message = "Caisse clôturée" + (f" — écart de {ecart} F" if ecart else "")
    return ServiceResult(True, message,
                         data={"id": cs.id, "attendu": attendu, "recu": recu,
                               "ecart": ecart, "statut": cs.statut})


def confirmer_reversement(session, session_id: int, montant_recu: int = 0,
                          note: str = "",
                          acteur: Optional[Utilisateur] = None) -> ServiceResult:
    """Confirmation par le responsable de quartier de la réception des fonds."""
    cs = session.get(CashSession, session_id)
    if not cs:
        return ServiceResult(False, "Session caisse introuvable")
    if cs.statut not in ("cloturee", "ecart"):
        return ServiceResult(False, "La caisse doit être clôturée avant confirmation")
    recu = int(montant_recu or cs.montant_recu or 0)
    cs.montant_recu = recu
    cs.confirme_par = getattr(acteur, "id", None)
    cs.date_reversement = datetime.utcnow()
    cs.ecart = recu - int(cs.montant_attendu or 0)
    cs.statut = "reversee" if cs.ecart == 0 else "ecart"
    if note:
        cs.note = ((cs.note or "") + " " + note.strip()).strip()
    publier_evenement(session, "caisse.reversement.confirme",
                      {"session_id": cs.id, "recu": recu, "ecart": cs.ecart},
                      idempotence_key=f"caisse-reversement:{cs.id}")
    session.commit()
    return ServiceResult(True, "Réception du reversement confirmée",
                         data={"id": cs.id, "ecart": cs.ecart})


def lister_caisses(session, acteur: Optional[Utilisateur] = None):
    q = session.query(CashSession).order_by(CashSession.opened_at.desc())
    role = _role(acteur)
    if role == ROLE_RESPONSABLE and acteur and acteur.point_id:
        q = q.filter(CashSession.point_id == acteur.point_id)
    return q.limit(100).all()


# --- Commerçants : contrats, allocations, inventaires (README §13) --------

REGIMES_MISE_A_DISPOSITION = ("credit", "consignation")
REGIMES_LIBELLES = {"credit": "Vente à crédit", "consignation": "Consignation"}


def lister_merchants(session, acteur: Optional[Utilisateur] = None):
    query = session.query(Merchant).order_by(Merchant.created_at.desc())
    role = _role(acteur)
    if role == ROLE_RESP_QUARTIER and acteur and acteur.quartier_id:
        query = query.filter(Merchant.quartier_id == acteur.quartier_id)
    elif role == ROLE_RESP_COMMUNE and acteur and acteur.commune_id:
        query = query.filter(Merchant.quartier_id.in_(
            session.query(Quartier.id).filter(Quartier.commune_id == acteur.commune_id)))
    elif role == ROLE_GERANT and acteur and acteur.departement_id:
        query = query.filter(Merchant.quartier_id.in_(
            session.query(Quartier.id).filter(
                Quartier.commune_id.in_(session.query(Commune.id).filter(
                    Commune.departement_id == acteur.departement_id)))))
    return query.all()


def creer_merchant(session, nom: str, type_commercant: str, contact: str = "",
                   telephone: str = "", adresse: str = "",
                   point_id: Optional[int] = None,
                   plafond_credit: int = 0,
                   acteur: Optional[Utilisateur] = None,
                   regime: str = "credit",
                   quartier_id: Optional[int] = None,
                   responsable_id: Optional[int] = None):
    if not nom or not nom.strip():
        return ServiceResult(False, "Nom requis")
    if type_commercant not in ("revendeur_direct", "transformateur"):
        return ServiceResult(False, "Type commerçant invalide")
    regime = (regime or "credit").strip().lower()
    if regime not in REGIMES_MISE_A_DISPOSITION:
        return ServiceResult(False, "Régime de mise à disposition invalide")
    role = _role(acteur)
    statut_validation = "actif" if role in (ROLE_DASH, ROLE_SUPER_ADMIN,
                                            ROLE_ADMIN, ROLE_RESP_QUARTIER) else "en_attente"
    merchant = Merchant(nom=nom.strip(), type_commercant=type_commercant,
                        contact=contact.strip(), telephone=telephone.strip(),
                        adresse=adresse.strip(), point_id=point_id,
                        plafond_credit=max(0, int(plafond_credit or 0)),
                        regime=regime,
                        quartier_id=quartier_id or getattr(acteur, "quartier_id", None),
                        responsable_id=responsable_id or getattr(acteur, "id", None),
                        statut_validation=statut_validation)
    session.add(merchant)
    session.flush()
    publier_evenement(session, "commercant.cree",
                      {"merchant_id": merchant.id, "nom": merchant.nom,
                       "type": merchant.type_commercant, "regime": regime},
                      idempotence_key=f"merchant:{merchant.id}")
    session.commit()
    journaliser(session, "merchant.create", acteur, "merchant", merchant.id, nom)
    return ServiceResult(True, "Commerçant créé", data={"id": merchant.id})


def valider_merchant(session, merchant_id: int,
                     acteur: Optional[Utilisateur] = None,
                     approuver: bool = True) -> ServiceResult:
    if _role(acteur) not in (ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN,
                             ROLE_RESP_QUARTIER, ROLE_RESP_COMMUNE):
        return ServiceResult(False, "Validation réservée au responsable de quartier",
                             erreur_code="DROIT_REFUSE")
    merchant = session.get(Merchant, merchant_id)
    if not merchant:
        return ServiceResult(False, "Commerçant introuvable")
    merchant.statut_validation = "actif" if approuver else "rejete"
    merchant.statut = "actif" if approuver else "inactif"
    session.commit()
    return ServiceResult(True, "Commerçant validé" if approuver else "Commerçant rejeté")


def creer_contrat_commercant(session, merchant_id: int, regime: str = "credit",
                             valeur_initiale: int = 0, conditions: str = "",
                             date_debut: Optional[date] = None,
                             date_fin: Optional[date] = None,
                             acteur: Optional[Utilisateur] = None,
                             statut: str = "actif") -> ServiceResult:
    merchant = session.get(Merchant, merchant_id)
    if not merchant:
        return ServiceResult(False, "Commerçant introuvable")
    regime = (regime or merchant.regime or "credit").strip().lower()
    if regime not in REGIMES_MISE_A_DISPOSITION:
        return ServiceResult(False, "Régime invalide")
    if statut not in ("brouillon", "actif", "clos"):
        return ServiceResult(False, "Statut de contrat invalide")
    contrat = ContratCommercant(
        merchant_id=merchant.id, regime=regime,
        valeur_initiale=max(0, int(valeur_initiale or 0)),
        conditions=(conditions or "").strip(),
        statut=statut, date_debut=date_debut or date.today(),
        date_fin=date_fin, signe_par=getattr(acteur, "id", None))
    session.add(contrat)
    session.flush()
    contrat.reference = f"CTR-{merchant.id}-{contrat.id}"
    if statut == "actif":
        merchant.regime = regime
        if merchant.statut_validation == "en_attente":
            merchant.statut_validation = "actif"
    publier_evenement(session, "commercant.contrat",
                      {"contrat_id": contrat.id, "merchant_id": merchant.id,
                       "regime": regime, "valeur": contrat.valeur_initiale},
                      idempotence_key=f"contrat:{contrat.id}")
    session.commit()
    journaliser(session, "merchant.contrat", acteur, "merchant", merchant.id,
                f"contrat={contrat.id} regime={regime}")
    return ServiceResult(True, "Contrat enregistré",
                         data={"id": contrat.id, "reference": contrat.reference})


def lister_contrats(session, merchant_id: Optional[int] = None):
    query = session.query(ContratCommercant).order_by(
        ContratCommercant.created_at.desc())
    if merchant_id:
        query = query.filter(ContratCommercant.merchant_id == merchant_id)
    return query.all()


def allouer_marchandise(session, merchant_id: int, produit_id: int,
                        quantite: int, contrat_id: Optional[int] = None,
                        valeur_unitaire: Optional[int] = None,
                        acteur: Optional[Utilisateur] = None) -> ServiceResult:
    merchant = session.get(Merchant, merchant_id)
    produit = session.get(Produit, produit_id)
    if not merchant or not produit:
        return ServiceResult(False, "Commerçant ou produit introuvable")
    if merchant.statut_validation != "actif":
        return ServiceResult(False, "Le commerçant doit être validé avant allocation")
    try:
        quantite = int(quantite or 0)
    except (TypeError, ValueError):
        return ServiceResult(False, "Quantité invalide")
    if quantite <= 0:
        return ServiceResult(False, "Quantité invalide")
    if int(produit.stock_global or 0) < quantite:
        return ServiceResult(False, f"Stock insuffisant ({produit.stock_global} disponible)")
    contrat = session.get(ContratCommercant, contrat_id) if contrat_id else None
    regime = (contrat.regime if contrat else merchant.regime) or "credit"
    if valeur_unitaire is None:
        valeur_unitaire = produit.prix_pour_categorie(merchant.categorie_commerciale)
    valeur_unitaire = max(0, int(valeur_unitaire or 0))
    valeur_totale = valeur_unitaire * quantite

    produit.stock_global = int(produit.stock_global or 0) - quantite
    mise = MiseADisposition(
        merchant_id=merchant.id, contrat_id=contrat.id if contrat else None,
        produit_id=produit.id, regime=regime, quantite=quantite,
        quantite_restante=quantite, valeur_unitaire=valeur_unitaire,
        valeur_totale=valeur_totale, statut="allouee",
        auteur_id=getattr(acteur, "id", None))
    session.add(mise)
    session.flush()
    session.add(StockMovement(
        produit_id=produit.id, quantite=quantite,
        unite=(produit.unite_base or "unité"),
        source_type="stock_general", destination_type="commercant",
        destination_id=merchant.id, type_mouvement="mise_a_disposition",
        reference=f"MAD-{mise.id}", motif=f"Allocation {merchant.nom}",
        statut="valide", auteur_id=getattr(acteur, "id", None)))
    if regime == "credit":
        merchant.dette = int(merchant.dette or 0) + valeur_totale
        passer_ecriture(
            session, f"Mise à disposition {merchant.nom} (crédit)",
            [
                {"compte_code": "411", "libelle": f"Créance {merchant.nom}",
                 "debit": valeur_totale, "credit": 0},
                {"compte_code": "211", "libelle": f"Stock {produit.nom}",
                 "debit": 0, "credit": valeur_totale},
            ],
            evenement="commercant.mise", reference=f"MAD-{mise.id}",
            idempotence_key=f"mise:{mise.id}", acteur=acteur)
    publier_evenement(session, "commercant.mise",
                      {"mise_id": mise.id, "merchant_id": merchant.id,
                       "produit_id": produit.id, "quantite": quantite,
                       "regime": regime, "valeur": valeur_totale},
                      idempotence_key=f"mise-event:{mise.id}")
    if merchant.quartier_id:
        for resp in _utilisateurs_role(session, ROLE_RESP_QUARTIER,
                                       quartier_id=merchant.quartier_id):
            _notifier(session, "Marchandises allouées",
                      f"{quantite} × {produit.nom} alloués à {merchant.nom} "
                      f"({REGIMES_LIBELLES.get(regime, regime)}).",
                      type="commercant", user_id=resp.id)
    session.commit()
    journaliser(session, "merchant.mise", acteur, "merchant", merchant.id,
                f"mise={mise.id} {quantite} x {produit.nom} regime={regime}")
    return ServiceResult(True, "Marchandise allouée",
                         data={"id": mise.id, "valeur": valeur_totale,
                               "regime": regime})


def lister_mises(session, merchant_id: Optional[int] = None):
    query = session.query(MiseADisposition).order_by(
        MiseADisposition.created_at.desc())
    if merchant_id:
        query = query.filter(MiseADisposition.merchant_id == merchant_id)
    return query.all()


def _mouvement_commercant(session, mise: MiseADisposition, quantite: int,
                          vendue: bool, montant: Optional[int],
                          acteur: Optional[Utilisateur]) -> ServiceResult:
    if quantite <= 0:
        return ServiceResult(False, "Quantité invalide")
    if quantite > int(mise.quantite_restante or 0):
        return ServiceResult(False, "Quantité supérieure au stock restant")
    merchant = mise.merchant
    montant = int(montant) if montant is not None else quantite * int(mise.valeur_unitaire or 0)
    if montant < 0:
        return ServiceResult(False, "Montant invalide")
    mise.quantite_restante = int(mise.quantite_restante or 0) - quantite
    if vendue:
        mise.quantite_vendue = int(mise.quantite_vendue or 0) + quantite
    else:
        mise.quantite_consommee = int(mise.quantite_consommee or 0) + quantite
    if mise.quantite_restante == 0:
        mise.statut = "cloturee"
    if mise.regime == "consignation":
        # En consignation, la dette naît des quantités vendues / consommées.
        merchant.dette = int(merchant.dette or 0) + montant
        passer_ecriture(
            session, f"{'Vente' if vendue else 'Consommation'} commerçant {merchant.nom}",
            [
                {"compte_code": "411", "libelle": f"Créance {merchant.nom}",
                 "debit": montant, "credit": 0},
                {"compte_code": "701", "libelle": f"Marchandises {merchant.nom}",
                 "debit": 0, "credit": montant},
            ],
            evenement="commercant.consommation", reference=f"MAD-{mise.id}",
            idempotence_key=f"mise-flux:{mise.id}:{mise.quantite_vendue}:{mise.quantite_consommee}",
            acteur=acteur)
    publier_evenement(
        session, "commercant.mouvement",
        {"mise_id": mise.id, "merchant_id": merchant.id, "quantite": quantite,
         "vendue": vendue, "montant": montant, "dette": merchant.dette},
        idempotence_key=f"mise-mouvement:{mise.id}:{mise.quantite_vendue}:{mise.quantite_consommee}")
    session.commit()
    return ServiceResult(True, "Mouvement enregistré",
                         data={"mise_id": mise.id, "restante": mise.quantite_restante,
                               "dette": merchant.dette})


def enregistrer_vente_commercant(session, mise_id: int, quantite: int,
                                 montant: Optional[int] = None,
                                 acteur: Optional[Utilisateur] = None) -> ServiceResult:
    mise = session.get(MiseADisposition, mise_id)
    if not mise:
        return ServiceResult(False, "Mise à disposition introuvable")
    return _mouvement_commercant(session, mise, int(quantite or 0), True,
                                 montant, acteur)


def enregistrer_consommation_commercant(session, mise_id: int, quantite: int,
                                        montant: Optional[int] = None,
                                        acteur: Optional[Utilisateur] = None) -> ServiceResult:
    mise = session.get(MiseADisposition, mise_id)
    if not mise:
        return ServiceResult(False, "Mise à disposition introuvable")
    return _mouvement_commercant(session, mise, int(quantite or 0), False,
                                 montant, acteur)


def regler_commercant(session, merchant_id: int, montant: int,
                      moyen: str = "especes", reference: str = "",
                      acteur: Optional[Utilisateur] = None) -> ServiceResult:
    merchant = session.get(Merchant, merchant_id)
    if not merchant:
        return ServiceResult(False, "Commerçant introuvable")
    try:
        montant = int(montant or 0)
    except (TypeError, ValueError):
        return ServiceResult(False, "Montant invalide")
    if montant <= 0:
        return ServiceResult(False, "Montant invalide")
    montant = min(montant, int(merchant.dette or 0))
    if montant <= 0:
        return ServiceResult(False, "Aucune dette à régler")
    compte_tresorerie = "531" if moyen in ("wave", "orange_money") else "571"
    merchant.dette = int(merchant.dette or 0) - montant
    merchant.montant_regle = int(merchant.montant_regle or 0) + montant
    passer_ecriture(
        session, f"Règlement commerçant {merchant.nom}",
        [
            {"compte_code": compte_tresorerie, "libelle": f"Encaissement {merchant.nom}",
             "debit": montant, "credit": 0},
            {"compte_code": "411", "libelle": f"Créance {merchant.nom}",
             "debit": 0, "credit": montant},
        ],
        evenement="commercant.reglement",
        reference=reference or f"REG-{merchant.id}",
        idempotence_key=f"reglement:{merchant.id}:{datetime.utcnow().isoformat()}",
        acteur=acteur)
    publier_evenement(session, "commercant.reglement",
                      {"merchant_id": merchant.id, "montant": montant,
                       "dette": merchant.dette},
                      idempotence_key=f"reglement-event:{merchant.id}:{datetime.utcnow().isoformat()}")
    session.commit()
    return ServiceResult(True, "Règlement enregistré",
                         data={"dette": merchant.dette,
                               "montant_regle": montant})


def inventaire_commercant(session, merchant_id: int, comptages: Dict[int, int],
                          commentaire: str = "",
                          acteur: Optional[Utilisateur] = None) -> ServiceResult:
    merchant = session.get(Merchant, merchant_id)
    if not merchant:
        return ServiceResult(False, "Commerçant introuvable")
    mises = (session.query(MiseADisposition)
             .filter(MiseADisposition.merchant_id == merchant_id,
                     MiseADisposition.statut == "allouee").all())
    if not mises:
        return ServiceResult(False, "Aucune marchandise à inventorier")
    lignes = []
    for mise in mises:
        constate = comptages.get(mise.id)
        if constate is None:
            continue
        try:
            constate = max(0, int(constate))
        except (TypeError, ValueError):
            continue
        theorique = int(mise.quantite_restante or 0)
        inventaire = InventaireCommercant(
            merchant_id=merchant.id, mise_id=mise.id, produit_id=mise.produit_id,
            quantite_constatee=constate, quantite_theorique=theorique,
            ecart=constate - theorique, statut="soumis",
            commentaire=(commentaire or "").strip(),
            auteur_id=getattr(acteur, "id", None))
        session.add(inventaire)
        lignes.append(inventaire)
    if not lignes:
        return ServiceResult(False, "Aucun comptage fourni")
    session.flush()
    publier_evenement(session, "commercant.inventaire",
                      {"merchant_id": merchant.id,
                       "lignes": [{"mise_id": l.mise_id, "ecart": l.ecart}
                                  for l in lignes]},
                      idempotence_key=f"inventaire-commercant:{merchant.id}:{datetime.utcnow().isoformat()}")
    session.commit()
    return ServiceResult(True, "Inventaire enregistré",
                         data={"lignes": len(lignes)})


def compte_commercant(session, merchant_id: int) -> Dict[str, Any]:
    merchant = session.get(Merchant, merchant_id)
    if not merchant:
        return {}
    mises = (session.query(MiseADisposition)
             .filter(MiseADisposition.merchant_id == merchant_id).all())
    return {
        "merchant": merchant,
        "recu": sum(int(m.quantite or 0) for m in mises),
        "vendu": sum(int(m.quantite_vendue or 0) for m in mises),
        "consomme": sum(int(m.quantite_consommee or 0) for m in mises),
        "restant": sum(int(m.quantite_restante or 0) for m in mises),
        "valeur_allouee": sum(int(m.valeur_totale or 0) for m in mises),
        "dette": int(merchant.dette or 0),
        "regle": int(merchant.montant_regle or 0),
        "regime": merchant.regime,
        "contrats": lister_contrats(session, merchant_id),
        "mises": mises,
    }


# --- Vérification du téléphone (README §3.2) ------------------------------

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
    return ServiceResult(True, "Code de vérification généré (démo).",
                         data={"code": code, "id": pv.id})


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
