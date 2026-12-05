"""Adaptateur de persistance — modèles SQLAlchemy et initialisation.

Par défaut l'application utilise SQLite (zéro dépendance externe, fichier dans
le volume `storage/`). Il est possible de pointer vers PostgreSQL en définissant
`DATABASE_URL` (ou `POSTGRES_DSN`) dans l'environnement, par exemple :

    DATABASE_URL=postgresql+psycopg2://cons:cons@postgres:5432/y_tioune

Les modèles couvrent les deux spécifications :

* ``README.md`` : points de vente, clients, prêts/paliers, paiements, ventes.
* ``readme_md.md`` : hiérarchie territoriale, activation des comptes, commandes,
  factures fournisseurs décomposées, comptabilité.
"""

from __future__ import annotations

import os
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
    func,
    inspect,
    text,
)
from sqlalchemy.orm import declarative_base, relationship, scoped_session, sessionmaker
from werkzeug.security import generate_password_hash

from ..domain.roles import (
    ROLE_ADMIN,
    ROLE_AGENT,
    ROLE_DASH,
    ROLE_EXTRA,
    ROLE_GERANT,
    ROLE_RESP_COMMUNE,
    ROLE_RESP_QUARTIER,
    ROLE_RESPONSABLE,
    ROLE_RH,
    ROLE_SUPER_ADMIN,
)

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STORAGE_PATH = os.getenv("STORAGE_PATH", os.path.join(PROJECT_DIR, "storage"))


def database_url() -> str:
    url = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_DSN")
    if url:
        if url.startswith("postgres://"):
            url = "postgresql+psycopg2://" + url[len("postgres://"):]
        elif url.startswith("postgresql+psycopg://"):
            url = "postgresql+psycopg2://" + url[len("postgresql+psycopg://"):]
        elif url.startswith("postgresql://") and "+" not in url:
            url = "postgresql+psycopg2://" + url[len("postgresql://"):]
        return url

    os.makedirs(STORAGE_PATH, exist_ok=True)
    sqlite_file = os.getenv("SQLITE_FILE", "ytioune.db")
    return "sqlite:///" + os.path.join(STORAGE_PATH, sqlite_file)


_URL = database_url()
_ENGINE_KWARGS = {"echo": os.getenv("SQL_ECHO", "false").lower() == "true", "future": True}
if _URL.startswith("sqlite"):
    _ENGINE_KWARGS["connect_args"] = {"check_same_thread": False}

engine = create_engine(_URL, **_ENGINE_KWARGS)
SessionLocal = scoped_session(
    sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
)
Base = declarative_base()


if _URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _pragmas_sqlite(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


# --- Hiérarchie territoriale (readme_md.md §1 et §3) -----------------------

class Departement(Base):
    __tablename__ = "departements"

    id = Column(Integer, primary_key=True)
    nom = Column(String(160), nullable=False, unique=True)
    code = Column(String(40), nullable=False, default="")
    gerant_id = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    gerant = relationship("Utilisateur", foreign_keys=[gerant_id])
    communes = relationship("Commune", back_populates="departement",
                            cascade="all, delete-orphan")


class Commune(Base):
    __tablename__ = "communes"
    __table_args__ = (UniqueConstraint("departement_id", "nom", name="uq_commune"),)

    id = Column(Integer, primary_key=True)
    nom = Column(String(160), nullable=False)
    departement_id = Column(Integer, ForeignKey("departements.id"), nullable=False)
    responsable_id = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    departement = relationship("Departement", back_populates="communes")
    responsable = relationship("Utilisateur", foreign_keys=[responsable_id])
    quartiers = relationship("Quartier", back_populates="commune",
                             cascade="all, delete-orphan")


class Quartier(Base):
    __tablename__ = "quartiers"
    __table_args__ = (UniqueConstraint("commune_id", "nom", name="uq_quartier"),)

    id = Column(Integer, primary_key=True)
    nom = Column(String(160), nullable=False)
    commune_id = Column(Integer, ForeignKey("communes.id"), nullable=False)
    responsable_id = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    commune = relationship("Commune", back_populates="quartiers")
    responsable = relationship("Utilisateur", foreign_keys=[responsable_id])


# --- Comptes ---------------------------------------------------------------

class Utilisateur(Base):
    """Compte du personnel ou client.

    L'activation se fait par lien sécurisé (readme_md.md §3) : le compte créé
    reste inactif jusqu'à la finalisation du mot de passe.
    """

    __tablename__ = "utilisateurs"

    id = Column(Integer, primary_key=True)
    username = Column(String(80), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(40), nullable=False, index=True)
    nom = Column(String(120), nullable=False, default="")
    prenom = Column(String(120), nullable=False, default="")
    email = Column(String(160), nullable=False, default="")
    telephone = Column(String(40), nullable=False, default="")
    adresse = Column(String(255), nullable=False, default="")
    actif = Column(Boolean, nullable=False, default=True)
    must_change_password = Column(Boolean, nullable=False, default=False)
    # État de compte explicite (README §3.4), distinct de l'état du crédit.
    etat_compte = Column(String(30), nullable=False, default="active")
    motif_etat = Column(Text, nullable=False, default="")

    point_id = Column(Integer, ForeignKey("points_de_vente.id"), nullable=True)
    departement_id = Column(Integer, ForeignKey("departements.id"), nullable=True)
    commune_id = Column(Integer, ForeignKey("communes.id"), nullable=True)
    quartier_id = Column(Integer, ForeignKey("quartiers.id"), nullable=True)

    activation_token = Column(String(120), nullable=True, index=True)
    activation_expires = Column(DateTime, nullable=True)
    created_by = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    validation_statut = Column(String(30), nullable=False, default="valide")  # valide/en_attente/rejete
    valide_par = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    valide_le = Column(DateTime, nullable=True)
    photo_profil = Column(String(255), nullable=True)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    departement = relationship("Departement", foreign_keys=[departement_id])
    commune = relationship("Commune", foreign_keys=[commune_id])
    quartier = relationship("Quartier", foreign_keys=[quartier_id])

    def set_password(self, raw: str) -> None:
        self.password_hash = generate_password_hash(raw)

    def check_password(self, raw: str) -> bool:
        from werkzeug.security import check_password_hash
        return check_password_hash(self.password_hash, raw)

    @property
    def nom_complet(self) -> str:
        return f"{self.prenom} {self.nom}".strip() or self.username


# --- Points de vente / produits -------------------------------------------

class PointDeVente(Base):
    __tablename__ = "points_de_vente"

    id = Column(Integer, primary_key=True)
    nom = Column(String(160), nullable=False)
    adresse = Column(String(255), nullable=False, default="")
    responsable_id = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    compte_wave = Column(String(120), nullable=False, default="")
    compte_orange_money = Column(String(120), nullable=False, default="")
    departement_id = Column(Integer, ForeignKey("departements.id"), nullable=True)
    commune_id = Column(Integer, ForeignKey("communes.id"), nullable=True)
    quartier_id = Column(Integer, ForeignKey("quartiers.id"), nullable=True)
    actif = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    responsable = relationship("Utilisateur", foreign_keys=[responsable_id])
    quartier = relationship("Quartier", foreign_keys=[quartier_id])
    inventaires = relationship("Inventaire", back_populates="point",
                               cascade="all, delete-orphan")


class Produit(Base):
    __tablename__ = "produits"

    id = Column(Integer, primary_key=True)
    nom = Column(String(160), nullable=False)
    categorie = Column(String(120), nullable=False, default="denrée")
    fournisseur = Column(String(160), nullable=False, default="")
    unite_base = Column(String(30), nullable=False, default="pièce")
    contenu_unitaire = Column(Float, nullable=False, default=1.0)

    # Références / identification (README §4.3)
    reference_interne = Column(String(80), nullable=False, default="")
    code_qr = Column(String(160), nullable=False, default="")
    code_barres = Column(String(120), nullable=False, default="")
    famille = Column(String(160), nullable=False, default="")

    # Unités (README §5)
    unite_achat = Column(String(30), nullable=False, default="")
    unite_stock = Column(String(30), nullable=False, default="")
    unite_vente = Column(String(30), nullable=False, default="")

    # Prix (README §7)
    prix_achat = Column(Integer, nullable=False, default=0)
    prix_vente = Column(Integer, nullable=False, default=0)  # compat = prix direct
    prix_vente_direct = Column(Integer, nullable=False, default=0)
    prix_vente_transformateur = Column(Integer, nullable=False, default=0)
    prix_vente_revendeur = Column(Integer, nullable=False, default=0)
    prix_unitaire_achat = Column(Integer, nullable=False, default=0)
    prix_unitaire_vente = Column(Integer, nullable=False, default=0)
    stock_global = Column(Integer, nullable=False, default=0)
    actif = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    inventaires = relationship("Inventaire", back_populates="produit",
                               cascade="all, delete-orphan")

    @property
    def valeur_stock(self) -> int:
        return int(self.stock_global or 0) * int(self.prix_achat or 0)

    def prix_pour_categorie(self, categorie: str = "direct") -> int:
        cat = (categorie or "direct").strip().lower()
        if cat in ("transformateur", "revendeur_transformateur"):
            return int(self.prix_vente_transformateur or self.prix_vente_direct or self.prix_vente or 0)
        if cat in ("revendeur_direct", "revendeur"):
            return int(self.prix_vente_revendeur or self.prix_vente_direct or self.prix_vente or 0)
        return int(self.prix_vente_direct or self.prix_vente or 0)


class Inventaire(Base):
    __tablename__ = "inventaires"
    __table_args__ = (UniqueConstraint("point_id", "produit_id", name="uq_inventaire"),)

    id = Column(Integer, primary_key=True)
    point_id = Column(Integer, ForeignKey("points_de_vente.id"), nullable=False)
    produit_id = Column(Integer, ForeignKey("produits.id"), nullable=False)
    quantite = Column(Integer, nullable=False, default=0)

    point = relationship("PointDeVente", back_populates="inventaires")
    produit = relationship("Produit", back_populates="inventaires")


# --- Clients / prêts -------------------------------------------------------

class Client(Base):
    __tablename__ = "clients"

    id = Column(Integer, primary_key=True)
    nom = Column(String(120), nullable=False)
    prenom = Column(String(120), nullable=False)
    adresse = Column(String(255), nullable=False, default="")
    telephone = Column(String(40), nullable=False, default="")
    photo_profil = Column(String(255), nullable=True)
    photo_identite = Column(String(255), nullable=True)

    categorie_commerciale = Column(String(40), nullable=False, default="direct")
    palier = Column(Integer, nullable=False, default=0)
    compte_rds = Column(Integer, nullable=False, default=0)  # prêts consécutifs en règle
    bloque = Column(Boolean, nullable=False, default=False)
    valide = Column(Boolean, nullable=False, default=False)

    agent_id = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    point_id = Column(Integer, ForeignKey("points_de_vente.id"), nullable=True)
    quartier_id = Column(Integer, ForeignKey("quartiers.id"), nullable=True)
    user_id = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    agent = relationship("Utilisateur", foreign_keys=[agent_id])
    point = relationship("PointDeVente", foreign_keys=[point_id])
    quartier = relationship("Quartier", foreign_keys=[quartier_id])
    utilisateur = relationship("Utilisateur", foreign_keys=[user_id])

    @property
    def nom_complet(self) -> str:
        return f"{self.prenom} {self.nom}".strip()


class Pret(Base):
    __tablename__ = "prets"

    id = Column(Integer, primary_key=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False, index=True)
    point_id = Column(Integer, ForeignKey("points_de_vente.id"), nullable=True)
    produit_id = Column(Integer, ForeignKey("produits.id"), nullable=True)
    quantite = Column(Integer, nullable=False, default=0)

    montant = Column(Integer, nullable=False, default=0)
    montant_rembourse = Column(Integer, nullable=False, default=0)
    date_accord = Column(Date, nullable=False, default=date.today)
    duree_jours = Column(Integer, nullable=False, default=15)
    date_echeance = Column(Date, nullable=False, default=date.today)
    date_solde = Column(Date, nullable=True)

    # en_cours | en_retard | bloque | solde
    statut = Column(String(20), nullable=False, default="en_cours", index=True)
    palier_initial = Column(Integer, nullable=False, default=0)
    cree_par = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    client = relationship("Client", foreign_keys=[client_id])
    point = relationship("PointDeVente", foreign_keys=[point_id])
    produit = relationship("Produit", foreign_keys=[produit_id])
    paiements = relationship("Paiement", back_populates="pret",
                             cascade="all, delete-orphan")

    @property
    def montant_restant(self) -> int:
        return max(0, int(self.montant) - int(self.montant_rembourse))

    @property
    def est_actif(self) -> bool:
        return self.statut in ("en_cours", "en_retard", "bloque")

    @property
    def jours_ecoules(self) -> int:
        return max(0, (date.today() - self.date_accord).days)


class Paiement(Base):
    __tablename__ = "paiements"

    id = Column(Integer, primary_key=True)
    pret_id = Column(Integer, ForeignKey("prets.id"), nullable=False, index=True)
    montant = Column(Integer, nullable=False, default=0)
    date_paiement = Column(Date, nullable=False, default=date.today)
    enregistre_par = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    pret = relationship("Pret", back_populates="paiements")


class Vente(Base):
    __tablename__ = "ventes"

    id = Column(Integer, primary_key=True)
    point_id = Column(Integer, ForeignKey("points_de_vente.id"), nullable=True)
    produit_id = Column(Integer, ForeignKey("produits.id"), nullable=False)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=True)
    quantite = Column(Integer, nullable=False, default=1)
    montant = Column(Integer, nullable=False, default=0)
    date_vente = Column(Date, nullable=False, default=date.today)
    enregistre_par = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    point = relationship("PointDeVente", foreign_keys=[point_id])
    produit = relationship("Produit", foreign_keys=[produit_id])
    client = relationship("Client", foreign_keys=[client_id])


class Compte(Base):
    """Comptabilité simplifiée : liquidités restantes de l'activité."""

    __tablename__ = "comptes"

    id = Column(Integer, primary_key=True)
    liquidites = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow,
                        onupdate=datetime.utcnow)


# --- Commandes (readme_md.md §4.A) ----------------------------------------

class Commande(Base):
    __tablename__ = "commandes"

    id = Column(Integer, primary_key=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False, index=True)
    point_id = Column(Integer, ForeignKey("points_de_vente.id"), nullable=False)
    statut = Column(String(30), nullable=False, default="en_attente", index=True)
    montant = Column(Integer, nullable=False, default=0)
    note = Column(Text, nullable=False, default="")
    paiement_statut = Column(String(30), nullable=False, default="non_paye")  # non_paye/en_attente/partiel/paye/rembourse
    montant_paye = Column(Integer, nullable=False, default=0)

    cree_par = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    validee_par = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    prete_par = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    retiree_par = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    date_validation = Column(DateTime, nullable=True)
    date_retrait = Column(DateTime, nullable=True)

    client = relationship("Client", foreign_keys=[client_id])
    point = relationship("PointDeVente", foreign_keys=[point_id])
    lignes = relationship("LigneCommande", back_populates="commande",
                          cascade="all, delete-orphan")

    @property
    def en_attente(self) -> bool:
        return self.statut == "en_attente"

    @property
    def retiree(self) -> bool:
        return self.statut == "retiree"


class LigneCommande(Base):
    __tablename__ = "lignes_commande"

    id = Column(Integer, primary_key=True)
    commande_id = Column(Integer, ForeignKey("commandes.id"), nullable=False)
    produit_id = Column(Integer, ForeignKey("produits.id"), nullable=False)
    quantite = Column(Integer, nullable=False, default=1)
    prix_unitaire = Column(Integer, nullable=False, default=0)
    montant = Column(Integer, nullable=False, default=0)

    commande = relationship("Commande", back_populates="lignes")
    produit = relationship("Produit", foreign_keys=[produit_id])


# --- Facturation fournisseur (readme_md.md §5) ----------------------------

class FactureFournisseur(Base):
    __tablename__ = "factures_fournisseur"

    id = Column(Integer, primary_key=True)
    fournisseur = Column(String(160), nullable=False)
    reference = Column(String(80), nullable=False, default="")
    date_facture = Column(Date, nullable=False, default=date.today)
    montant_total = Column(Integer, nullable=False, default=0)
    frais = Column(Integer, nullable=False, default=0)
    fournisseur_id = Column(Integer, ForeignKey("fournisseurs.id"), nullable=True)
    cle_idempotence = Column(String(160), nullable=False, default="")
    statut = Column(String(30), nullable=False, default="enregistree")
    cree_par = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    lignes = relationship("LigneFacture", back_populates="facture",
                          cascade="all, delete-orphan")


class LigneFacture(Base):
    __tablename__ = "lignes_facture"

    id = Column(Integer, primary_key=True)
    facture_id = Column(Integer, ForeignKey("factures_fournisseur.id"), nullable=False)
    produit_id = Column(Integer, ForeignKey("produits.id"), nullable=True)
    designation = Column(String(200), nullable=False)
    conditionnement = Column(String(80), nullable=False, default="")

    nombre_colis = Column(Integer, nullable=False, default=1)
    contenu_par_colis = Column(Float, nullable=False, default=1.0)
    unite_base = Column(String(30), nullable=False, default="pièce")
    cout_total = Column(Integer, nullable=False, default=0)

    quantite_base = Column(Float, nullable=False, default=0.0)
    reference_lot = Column(String(120), nullable=False, default="")
    prix_unitaire_achat = Column(Integer, nullable=False, default=0)
    prix_unitaire_vente = Column(Integer, nullable=False, default=0)
    prix_vente_direct = Column(Integer, nullable=False, default=0)
    prix_vente_transformateur = Column(Integer, nullable=False, default=0)
    prix_vente_revendeur = Column(Integer, nullable=False, default=0)

    facture = relationship("FactureFournisseur", back_populates="lignes")
    produit = relationship("Produit", foreign_keys=[produit_id])


# --- Extensions README (audit, notifications, téléphone, caisse, commerçants) ---

class PhoneVerification(Base):
    __tablename__ = "phone_verifications"
    id = Column(Integer, primary_key=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False, index=True)
    telephone = Column(String(40), nullable=False)
    code = Column(String(12), nullable=False)
    expires_at = Column(DateTime, nullable=False)
    attempts = Column(Integer, nullable=False, default=0)
    verified_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    client = relationship("Client", foreign_keys=[client_id])


class Notification(Base):
    __tablename__ = "notifications"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True, index=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=True, index=True)
    type = Column(String(60), nullable=False, default="info")
    titre = Column(String(160), nullable=False)
    message = Column(Text, nullable=False, default="")
    lu = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True, index=True)
    action = Column(String(120), nullable=False)
    entity_type = Column(String(80), nullable=False, default="")
    entity_id = Column(String(80), nullable=False, default="")
    details = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class CashSession(Base):
    __tablename__ = "cash_sessions"
    id = Column(Integer, primary_key=True)
    point_id = Column(Integer, ForeignKey("points_de_vente.id"), nullable=False, index=True)
    opened_by = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    closed_by = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    ouverture_montant = Column(Integer, nullable=False, default=0)
    cloture_montant = Column(Integer, nullable=False, default=0)
    statut = Column(String(30), nullable=False, default="ouverte")  # ouverte/cloturee
    opened_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    closed_at = Column(DateTime, nullable=True)
    note = Column(Text, nullable=False, default="")
    # Journal de caisse / remise quotidienne (README §11)
    ventes_total = Column(Integer, nullable=False, default=0)
    paiements_total = Column(Integer, nullable=False, default=0)
    remboursements_total = Column(Integer, nullable=False, default=0)
    depenses_total = Column(Integer, nullable=False, default=0)
    montant_attendu = Column(Integer, nullable=False, default=0)
    montant_reverse = Column(Integer, nullable=False, default=0)
    montant_recu = Column(Integer, nullable=False, default=0)
    ecart = Column(Integer, nullable=False, default=0)
    confirme_par = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    date_reversement = Column(DateTime, nullable=True)
    point = relationship("PointDeVente", foreign_keys=[point_id])


class Merchant(Base):
    __tablename__ = "merchants"
    id = Column(Integer, primary_key=True)
    nom = Column(String(160), nullable=False)
    type_commercant = Column(String(40), nullable=False, default="revendeur_direct")  # revendeur_direct/transformateur
    contact = Column(String(120), nullable=False, default="")
    telephone = Column(String(40), nullable=False, default="")
    adresse = Column(String(255), nullable=False, default="")
    point_id = Column(Integer, ForeignKey("points_de_vente.id"), nullable=True)
    quartier_id = Column(Integer, ForeignKey("quartiers.id"), nullable=True)
    categorie_commerciale = Column(String(40), nullable=False, default="revendeur_direct")
    statut = Column(String(30), nullable=False, default="actif")
    statut_validation = Column(String(30), nullable=False, default="actif")  # prospect/en_attente/actif/suspendu
    plafond_credit = Column(Integer, nullable=False, default=0)
    plafond_max = Column(Integer, nullable=False, default=0)
    regime = Column(String(20), nullable=False, default="credit")  # credit/consignation
    dette = Column(Integer, nullable=False, default=0)
    montant_regle = Column(Integer, nullable=False, default=0)
    responsable_id = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    point = relationship("PointDeVente", foreign_keys=[point_id])
    quartier = relationship("Quartier", foreign_keys=[quartier_id])
    responsable = relationship("Utilisateur", foreign_keys=[responsable_id])
    contrats = relationship("ContratCommercant", back_populates="merchant",
                            cascade="all, delete-orphan")
    mises = relationship("MiseADisposition", back_populates="merchant",
                         cascade="all, delete-orphan")


class StockMovement(Base):
    __tablename__ = "stock_movements"
    id = Column(Integer, primary_key=True)
    produit_id = Column(Integer, ForeignKey("produits.id"), nullable=False, index=True)
    quantite = Column(Integer, nullable=False)
    unite = Column(String(30), nullable=False, default="unité")
    source_type = Column(String(40), nullable=False, default="")  # fournisseur/stock_general/point/commercant
    source_id = Column(Integer, nullable=True)
    destination_type = Column(String(40), nullable=False, default="")
    destination_id = Column(Integer, nullable=True)
    type_mouvement = Column(String(40), nullable=False, default="ajustement")
    reference = Column(String(120), nullable=False, default="")
    lot = Column(String(120), nullable=False, default="")
    motif = Column(Text, nullable=False, default="")
    statut = Column(String(30), nullable=False, default="valide")
    auteur_id = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    produit = relationship("Produit", foreign_keys=[produit_id])
    auteur = relationship("Utilisateur", foreign_keys=[auteur_id])


# --- Fournisseurs, lots, prix, stock (README 4/5/6/7/8) --------------------

class Fournisseur(Base):
    __tablename__ = "fournisseurs"
    id = Column(Integer, primary_key=True)
    nom = Column(String(160), nullable=False, unique=True)
    contact = Column(String(120), nullable=False, default="")
    telephone = Column(String(40), nullable=False, default="")
    adresse = Column(String(255), nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class HistoriquePrix(Base):
    __tablename__ = "historique_prix"
    id = Column(Integer, primary_key=True)
    produit_id = Column(Integer, ForeignKey("produits.id"), nullable=False, index=True)
    categorie_commerciale = Column(String(40), nullable=False, default="direct")
    ancien_prix = Column(Integer, nullable=False, default=0)
    nouveau_prix = Column(Integer, nullable=False, default=0)
    auteur_id = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    motif = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class DemandeAugmentation(Base):
    __tablename__ = "demandes_augmentation"
    id = Column(Integer, primary_key=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False, index=True)
    ancien_plafond = Column(Integer, nullable=False, default=0)
    plafond_demande = Column(Integer, nullable=False, default=0)
    statut = Column(String(30), nullable=False, default="en_attente")
    motif = Column(Text, nullable=False, default="")
    demandeur_id = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    valide_par = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    traite_at = Column(DateTime, nullable=True)
    client = relationship("Client", foreign_keys=[client_id])


class LotAchat(Base):
    __tablename__ = "lots_achat"
    id = Column(Integer, primary_key=True)
    facture_id = Column(Integer, ForeignKey("factures_fournisseur.id"), nullable=True, index=True)
    produit_id = Column(Integer, ForeignKey("produits.id"), nullable=False, index=True)
    reference = Column(String(120), nullable=False, default="")
    fournisseur = Column(String(160), nullable=False, default="")
    conditionnement = Column(String(80), nullable=False, default="")
    nombre_colis = Column(Integer, nullable=False, default=0)
    contenu_par_colis = Column(Float, nullable=False, default=0.0)
    quantite_base = Column(Float, nullable=False, default=0.0)
    cout_total = Column(Integer, nullable=False, default=0)
    prix_unitaire_achat = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


# --- Paiements mobiles (README §10) ---------------------------------------

class PaiementMobile(Base):
    """Paiement Wave / Orange Money avec confirmation serveur à serveur.

    Le statut est explicite et ne peut avancer que par transition contrôlée.
    ``idempotence_key`` empêche le double enregistrement d'un même paiement.
    """

    __tablename__ = "paiements_mobile"
    id = Column(Integer, primary_key=True)
    reference = Column(String(80), nullable=False, unique=True, index=True)
    moyen = Column(String(30), nullable=False, default="wave")  # wave/orange_money
    telephone = Column(String(40), nullable=False, default="")
    montant = Column(Integer, nullable=False, default=0)
    statut = Column(String(30), nullable=False, default="en_attente", index=True)
    commande_id = Column(Integer, ForeignKey("commandes.id"), nullable=True)
    vente_id = Column(Integer, ForeignKey("ventes.id"), nullable=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=True)
    point_id = Column(Integer, ForeignKey("points_de_vente.id"), nullable=True)
    initie_par = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    confirme_par = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    reference_externe = Column(String(120), nullable=False, default="")
    note = Column(Text, nullable=False, default="")
    idempotence_key = Column(String(160), nullable=True, unique=True)
    date_initiation = Column(DateTime, nullable=False, default=datetime.utcnow)
    date_confirmation = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    commande = relationship("Commande", foreign_keys=[commande_id])
    vente = relationship("Vente", foreign_keys=[vente_id])
    client = relationship("Client", foreign_keys=[client_id])
    point = relationship("PointDeVente", foreign_keys=[point_id])


# --- Journal de caisse (README §11) ---------------------------------------

class MouvementCaisse(Base):
    __tablename__ = "mouvements_caisse"
    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("cash_sessions.id"), nullable=False, index=True)
    type_mouvement = Column(String(40), nullable=False, default="vente")  # vente/paiement/remboursement/depense/reversement/ajustement
    moyen = Column(String(30), nullable=False, default="especes")
    montant = Column(Integer, nullable=False, default=0)
    reference = Column(String(120), nullable=False, default="")
    motif = Column(Text, nullable=False, default="")
    auteur_id = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    session = relationship("CashSession", foreign_keys=[session_id])


# --- Contrats et mises à disposition des commerçants (README §13) ---------

class ContratCommercant(Base):
    __tablename__ = "contrats_commercant"
    id = Column(Integer, primary_key=True)
    merchant_id = Column(Integer, ForeignKey("merchants.id"), nullable=False, index=True)
    reference = Column(String(80), nullable=False, default="")
    regime = Column(String(20), nullable=False, default="credit")  # credit/consignation
    valeur_initiale = Column(Integer, nullable=False, default=0)
    conditions = Column(Text, nullable=False, default="")
    statut = Column(String(30), nullable=False, default="brouillon")  # brouillon/actif/clos
    date_debut = Column(Date, nullable=True)
    date_fin = Column(Date, nullable=True)
    signe_par = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    merchant = relationship("Merchant", back_populates="contrats")


class MiseADisposition(Base):
    __tablename__ = "mises_a_disposition"
    id = Column(Integer, primary_key=True)
    merchant_id = Column(Integer, ForeignKey("merchants.id"), nullable=False, index=True)
    contrat_id = Column(Integer, ForeignKey("contrats_commercant.id"), nullable=True)
    produit_id = Column(Integer, ForeignKey("produits.id"), nullable=False, index=True)
    regime = Column(String(20), nullable=False, default="credit")
    quantite = Column(Integer, nullable=False, default=0)
    quantite_vendue = Column(Integer, nullable=False, default=0)
    quantite_consommee = Column(Integer, nullable=False, default=0)
    quantite_restante = Column(Integer, nullable=False, default=0)
    valeur_unitaire = Column(Integer, nullable=False, default=0)
    valeur_totale = Column(Integer, nullable=False, default=0)
    statut = Column(String(30), nullable=False, default="allouee")  # allouee/cloturee
    date_allocation = Column(DateTime, nullable=False, default=datetime.utcnow)
    auteur_id = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    merchant = relationship("Merchant", back_populates="mises")
    produit = relationship("Produit", foreign_keys=[produit_id])
    contrat = relationship("ContratCommercant", foreign_keys=[contrat_id])


class InventaireCommercant(Base):
    __tablename__ = "inventaires_commercant"
    id = Column(Integer, primary_key=True)
    merchant_id = Column(Integer, ForeignKey("merchants.id"), nullable=False, index=True)
    mise_id = Column(Integer, ForeignKey("mises_a_disposition.id"), nullable=True)
    produit_id = Column(Integer, ForeignKey("produits.id"), nullable=False)
    quantite_constatee = Column(Integer, nullable=False, default=0)
    quantite_theorique = Column(Integer, nullable=False, default=0)
    ecart = Column(Integer, nullable=False, default=0)
    statut = Column(String(30), nullable=False, default="soumis")  # soumis/valide/rejete
    commentaire = Column(Text, nullable=False, default="")
    auteur_id = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    merchant = relationship("Merchant", foreign_keys=[merchant_id])
    produit = relationship("Produit", foreign_keys=[produit_id])


# --- Comptabilité en partie double (README §16.5) -------------------------

class EcritureComptable(Base):
    """Écriture comptable immuable (partie double)."""

    __tablename__ = "ecritures_comptables"
    id = Column(Integer, primary_key=True)
    reference = Column(String(80), nullable=False, default="", index=True)
    libelle = Column(String(255), nullable=False, default="")
    evenement = Column(String(60), nullable=False, default="", index=True)
    date_ecriture = Column(Date, nullable=False, default=date.today)
    idempotence_key = Column(String(160), nullable=True, unique=True)
    created_by = Column(Integer, ForeignKey("utilisateurs.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    lignes = relationship("LigneEcriture", back_populates="ecriture",
                          cascade="all, delete-orphan")


class LigneEcriture(Base):
    __tablename__ = "lignes_ecriture"
    id = Column(Integer, primary_key=True)
    ecriture_id = Column(Integer, ForeignKey("ecritures_comptables.id"), nullable=False, index=True)
    compte_code = Column(String(20), nullable=False, index=True)
    libelle = Column(String(255), nullable=False, default="")
    debit = Column(Integer, nullable=False, default=0)
    credit = Column(Integer, nullable=False, default=0)
    ecriture = relationship("EcritureComptable", back_populates="lignes")


# --- Transactional Outbox (README §22) ------------------------------------

class OutboxEvent(Base):
    __tablename__ = "outbox_events"
    id = Column(Integer, primary_key=True)
    topic = Column(String(120), nullable=False, default="y-tioune.events")
    event_type = Column(String(80), nullable=False, index=True)
    payload = Column(Text, nullable=False, default="{}")
    idempotence_key = Column(String(160), nullable=True, unique=True)
    statut = Column(String(30), nullable=False, default="pending", index=True)
    tentatives = Column(Integer, nullable=False, default=0)
    derniere_erreur = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    published_at = Column(DateTime, nullable=True)


# --- Initialisation / seed -------------------------------------------------

_ADDED_COLUMNS = {
    "utilisateurs": [
        ("email", "VARCHAR(160) NOT NULL DEFAULT ''"),
        ("telephone", "VARCHAR(40) NOT NULL DEFAULT ''"),
        ("adresse", "VARCHAR(255) NOT NULL DEFAULT ''"),
        ("must_change_password", "BOOLEAN NOT NULL DEFAULT 0"),
        ("departement_id", "INTEGER"),
        ("commune_id", "INTEGER"),
        ("quartier_id", "INTEGER"),
        ("activation_token", "VARCHAR(120)"),
        ("activation_expires", "DATETIME"),
        ("created_by", "INTEGER"),
        ("validation_statut", "VARCHAR(30) NOT NULL DEFAULT 'valide'"),
        ("valide_par", "INTEGER"),
        ("valide_le", "DATETIME"),
        ("photo_profil", "VARCHAR(255)"),
        ("etat_compte", "VARCHAR(30) NOT NULL DEFAULT 'active'"),
        ("motif_etat", "TEXT NOT NULL DEFAULT ''"),
    ],
    "clients": [
        ("telephone", "VARCHAR(40) NOT NULL DEFAULT ''"),
        ("quartier_id", "INTEGER"),
        ("categorie_commerciale", "VARCHAR(40) NOT NULL DEFAULT 'direct'"),
    ],
    "produits": [
        ("fournisseur", "VARCHAR(160) NOT NULL DEFAULT ''"),
        ("unite_base", "VARCHAR(30) NOT NULL DEFAULT 'pièce'"),
        ("contenu_unitaire", "FLOAT NOT NULL DEFAULT 1"),
        ("prix_unitaire_achat", "INTEGER NOT NULL DEFAULT 0"),
        ("prix_unitaire_vente", "INTEGER NOT NULL DEFAULT 0"),
        ("reference_interne", "VARCHAR(80) NOT NULL DEFAULT ''"),
        ("code_qr", "VARCHAR(160) NOT NULL DEFAULT ''"),
        ("code_barres", "VARCHAR(120) NOT NULL DEFAULT ''"),
        ("famille", "VARCHAR(160) NOT NULL DEFAULT ''"),
        ("unite_achat", "VARCHAR(30) NOT NULL DEFAULT ''"),
        ("unite_stock", "VARCHAR(30) NOT NULL DEFAULT ''"),
        ("unite_vente", "VARCHAR(30) NOT NULL DEFAULT ''"),
        ("prix_vente_direct", "INTEGER NOT NULL DEFAULT 0"),
        ("prix_vente_transformateur", "INTEGER NOT NULL DEFAULT 0"),
        ("prix_vente_revendeur", "INTEGER NOT NULL DEFAULT 0"),
        ("actif", "BOOLEAN NOT NULL DEFAULT TRUE"),
    ],
    "lignes_facture": [
        ("reference_lot", "VARCHAR(120) NOT NULL DEFAULT ''"),
        ("prix_vente_direct", "INTEGER NOT NULL DEFAULT 0"),
        ("prix_vente_transformateur", "INTEGER NOT NULL DEFAULT 0"),
        ("prix_vente_revendeur", "INTEGER NOT NULL DEFAULT 0"),
    ],
    "factures_fournisseur": [
        ("fournisseur_id", "INTEGER"),
        ("cle_idempotence", "VARCHAR(160) NOT NULL DEFAULT ''"),
        ("frais", "INTEGER NOT NULL DEFAULT 0"),
    ],
    "merchants": [
        ("categorie_commerciale", "VARCHAR(40) NOT NULL DEFAULT 'revendeur_direct'"),
        ("plafond_max", "INTEGER NOT NULL DEFAULT 0"),
        ("quartier_id", "INTEGER"),
        ("statut_validation", "VARCHAR(30) NOT NULL DEFAULT 'actif'"),
        ("regime", "VARCHAR(20) NOT NULL DEFAULT 'credit'"),
        ("dette", "INTEGER NOT NULL DEFAULT 0"),
        ("montant_regle", "INTEGER NOT NULL DEFAULT 0"),
        ("responsable_id", "INTEGER"),
    ],
    "points_de_vente": [
        ("departement_id", "INTEGER"),
        ("commune_id", "INTEGER"),
        ("quartier_id", "INTEGER"),
        ("compte_wave", "VARCHAR(120) NOT NULL DEFAULT ''"),
        ("compte_orange_money", "VARCHAR(120) NOT NULL DEFAULT ''"),
    ],
    "prets": [
        ("duree_jours", "INTEGER NOT NULL DEFAULT 15"),
    ],
    "cash_sessions": [
        ("ventes_total", "INTEGER NOT NULL DEFAULT 0"),
        ("paiements_total", "INTEGER NOT NULL DEFAULT 0"),
        ("remboursements_total", "INTEGER NOT NULL DEFAULT 0"),
        ("depenses_total", "INTEGER NOT NULL DEFAULT 0"),
        ("montant_attendu", "INTEGER NOT NULL DEFAULT 0"),
        ("montant_reverse", "INTEGER NOT NULL DEFAULT 0"),
        ("montant_recu", "INTEGER NOT NULL DEFAULT 0"),
        ("ecart", "INTEGER NOT NULL DEFAULT 0"),
        ("confirme_par", "INTEGER"),
        ("date_reversement", "DATETIME"),
    ],
    "commandes": [
        ("paiement_statut", "VARCHAR(30) NOT NULL DEFAULT 'non_paye'"),
        ("montant_paye", "INTEGER NOT NULL DEFAULT 0"),
    ],
}


def _ensure_columns() -> None:
    """Ajoute les colonnes manquantes des bases déjà créées (SQLite/Postgres)."""
    inspector = inspect(engine)
    dialect = engine.dialect.name
    tables = set(inspector.get_table_names())

    def _ddl_adaptee(ddl: str) -> str:
        # Les DDL de ``_ADDED_COLUMNS`` sont écrites en syntaxe SQLite : on les
        # traduit pour PostgreSQL (TIMESTAMP, booléens littéraux).
        if dialect == "postgresql":
            ddl = ddl.replace("DATETIME", "TIMESTAMP")
            ddl = ddl.replace("BOOLEAN NOT NULL DEFAULT 0",
                              "BOOLEAN NOT NULL DEFAULT FALSE")
            ddl = ddl.replace("BOOLEAN NOT NULL DEFAULT 1",
                              "BOOLEAN NOT NULL DEFAULT TRUE")
        elif dialect == "sqlite":
            ddl = ddl.replace("TRUE", "1").replace("FALSE", "0")
        return ddl

    for table, colonnes in _ADDED_COLUMNS.items():
        if table not in tables:
            continue
        existantes = {col["name"] for col in inspector.get_columns(table)}
        for nom, ddl in colonnes:
            if nom in existantes:
                continue
            with engine.begin() as conn:
                conn.execute(text(
                    f"ALTER TABLE {table} ADD COLUMN {nom} {_ddl_adaptee(ddl)}"))


def init_db(seed: bool = True) -> None:
    Base.metadata.create_all(engine)
    _ensure_columns()
    if seed:
        _seed()


def _seed() -> None:
    session = SessionLocal()
    try:
        if session.query(Utilisateur).count() > 0:
            return

        # Compte système Dash uniquement (créé au démarrage).
        # Le propriétaire/admin est créé ensuite par Dash via l'interface, avec lien email d'activation.
        dash_username = (os.getenv("DASH_USER", "dash") or "dash").strip()
        dash_password = os.getenv("DASH_PWD", "change-me")
        dash_email = os.getenv("DASH_EMAIL", "").strip()
        dash_phone = os.getenv("DASH_PHONE", "").strip()
        dash_nom = os.getenv("DASH_NOM", "dash").strip() or "dash"

        dash = Utilisateur(
            username=dash_username,
            role=ROLE_DASH,
            nom=dash_nom,
            prenom="",
            email=dash_email,
            telephone=dash_phone,
            actif=True,
            validation_statut="valide",
        )
        dash.set_password(dash_password)
        session.add(dash)
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_session():
    """Retourne une session SQLAlchemy pour le thread courant."""
    return SessionLocal()
