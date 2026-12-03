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

    prix_achat = Column(Integer, nullable=False, default=0)
    prix_vente = Column(Integer, nullable=False, default=0)
    prix_unitaire_achat = Column(Integer, nullable=False, default=0)
    prix_unitaire_vente = Column(Integer, nullable=False, default=0)
    stock_global = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    inventaires = relationship("Inventaire", back_populates="produit",
                               cascade="all, delete-orphan")

    @property
    def valeur_stock(self) -> int:
        return int(self.stock_global or 0) * int(self.prix_achat or 0)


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
    prix_unitaire_achat = Column(Integer, nullable=False, default=0)
    prix_unitaire_vente = Column(Integer, nullable=False, default=0)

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
    statut = Column(String(30), nullable=False, default="actif")
    plafond_credit = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    point = relationship("PointDeVente", foreign_keys=[point_id])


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
    ],
    "clients": [
        ("telephone", "VARCHAR(40) NOT NULL DEFAULT ''"),
        ("quartier_id", "INTEGER"),
    ],
    "produits": [
        ("fournisseur", "VARCHAR(160) NOT NULL DEFAULT ''"),
        ("unite_base", "VARCHAR(30) NOT NULL DEFAULT 'pièce'"),
        ("contenu_unitaire", "FLOAT NOT NULL DEFAULT 1"),
        ("prix_unitaire_achat", "INTEGER NOT NULL DEFAULT 0"),
        ("prix_unitaire_vente", "INTEGER NOT NULL DEFAULT 0"),
    ],
    "points_de_vente": [
        ("departement_id", "INTEGER"),
        ("commune_id", "INTEGER"),
        ("quartier_id", "INTEGER"),
    ],
}


def _ensure_columns() -> None:
    """Ajoute les colonnes manquantes des bases déjà créées (SQLite/Postgres)."""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    for table, colonnes in _ADDED_COLUMNS.items():
        if table not in tables:
            continue
        existantes = {col["name"] for col in inspector.get_columns(table)}
        for nom, ddl in colonnes:
            if nom in existantes:
                continue
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {nom} {ddl}"))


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
