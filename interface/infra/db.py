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

        # --- Comptes de démonstration (les deux README) ---
        dash = Utilisateur(username="dash", role=ROLE_DASH,
                           nom="Système", prenom="Dash", email="dash@example.com")
        dash.set_password("dash123")
        superadmin = Utilisateur(username="superadmin", role=ROLE_SUPER_ADMIN,
                                 nom="Propriétaire", prenom="Super",
                                 email="superadmin@example.com")
        superadmin.set_password("super123")
        admin = Utilisateur(username="admin", role=ROLE_ADMIN,
                            nom="Administrateur", prenom="Système",
                            email="admin@example.com")
        admin.set_password("admin123")
        rh = Utilisateur(username="rh", role=ROLE_RH, nom="Ndiaye", prenom="Fatou",
                         email="rh@example.com")
        rh.set_password("rh123")
        resp = Utilisateur(username="resp1", role=ROLE_RESPONSABLE,
                           nom="Fall", prenom="Moussa", email="resp1@example.com")
        resp.set_password("resp123")
        agent = Utilisateur(username="agent1", role=ROLE_AGENT,
                            nom="Sarr", prenom="Aminata", email="agent1@example.com")
        agent.set_password("agent123")
        extra = Utilisateur(username="extra1", role=ROLE_EXTRA,
                            nom="Diop", prenom="Étude", email="extra1@example.com")
        extra.set_password("extra123")
        gerant = Utilisateur(username="gerant", role=ROLE_GERANT,
                             nom="Sow", prenom="Abdou", email="gerant@example.com")
        gerant.set_password("gerant123")
        commune = Utilisateur(username="commune", role=ROLE_RESP_COMMUNE,
                              nom="Faye", prenom="Ndèye", email="commune@example.com")
        commune.set_password("commune123")
        quartier = Utilisateur(username="quartier", role=ROLE_RESP_QUARTIER,
                               nom="Gueye", prenom="Ibrahima",
                               email="quartier@example.com")
        quartier.set_password("quartier123")
        session.add_all([dash, superadmin, admin, rh, resp, agent, extra,
                         gerant, commune, quartier])
        session.flush()

        # --- Hiérarchie territoriale ---
        dakar = Departement(nom="Dakar", code="DK", gerant_id=gerant.id)
        thies = Departement(nom="Thiès", code="TH")
        session.add_all([dakar, thies])
        session.flush()

        plateau = Commune(nom="Dakar Plateau", departement_id=dakar.id,
                          responsable_id=commune.id)
        grand_dakar = Commune(nom="Grand Dakar", departement_id=dakar.id)
        thies_commune = Commune(nom="Thiès Commune", departement_id=thies.id)
        session.add_all([plateau, grand_dakar, thies_commune])
        session.flush()

        medina = Quartier(nom="Médina", commune_id=plateau.id,
                          responsable_id=quartier.id)
        grand_yoff = Quartier(nom="Grand Yoff", commune_id=grand_dakar.id)
        thies_centre = Quartier(nom="Thiès Centre", commune_id=thies_commune.id)
        session.add_all([medina, grand_yoff, thies_centre])
        session.flush()

        gerant.departement_id = dakar.id
        commune.commune_id = plateau.id
        commune.departement_id = dakar.id
        quartier.quartier_id = medina.id
        quartier.commune_id = plateau.id
        quartier.departement_id = dakar.id

        # --- Points de vente ---
        point_dakar = PointDeVente(nom="Point Dakar Centre",
                                   adresse="Avenue Cheikh Anta Diop, Dakar",
                                   responsable_id=resp.id,
                                   departement_id=dakar.id,
                                   commune_id=plateau.id,
                                   quartier_id=medina.id)
        point_thies = PointDeVente(nom="Point Thiès",
                                   adresse="Route de Mbour, Thiès",
                                   departement_id=thies.id,
                                   commune_id=thies_commune.id,
                                   quartier_id=thies_centre.id)
        session.add_all([point_dakar, point_thies])
        session.flush()
        resp.point_id = point_dakar.id
        resp.quartier_id = medina.id
        resp.commune_id = plateau.id
        resp.departement_id = dakar.id
        agent.point_id = point_dakar.id
        agent.quartier_id = medina.id
        agent.commune_id = plateau.id
        agent.departement_id = dakar.id

        # --- Produits (prix unitaires + conditionnement) ---
        produits = [
            Produit(nom="Riz", categorie="denrée", fournisseur="Riz du Fleuve",
                    unite_base="kg", contenu_unitaire=50,
                    prix_achat=18_000, prix_vente=22_000,
                    prix_unitaire_achat=360, prix_unitaire_vente=500,
                    stock_global=40),
            Produit(nom="Huile", categorie="denrée", fournisseur="Senhuile",
                    unite_base="litre", contenu_unitaire=5,
                    prix_achat=5_500, prix_vente=7_000,
                    prix_unitaire_achat=1_100, prix_unitaire_vente=1_400,
                    stock_global=60),
            Produit(nom="Sucre", categorie="denrée", fournisseur="CSS",
                    unite_base="kg", contenu_unitaire=50,
                    prix_achat=22_000, prix_vente=27_000,
                    prix_unitaire_achat=440, prix_unitaire_vente=600,
                    stock_global=25),
            Produit(nom="Savon", categorie="hygiène", fournisseur="Sodefitex",
                    unite_base="pièce", contenu_unitaire=1,
                    prix_achat=400, prix_vente=600,
                    prix_unitaire_achat=400, prix_unitaire_vente=600,
                    stock_global=300),
            Produit(nom="Lait en poudre", categorie="denrée", fournisseur="Laitiers",
                    unite_base="sachet", contenu_unitaire=1,
                    prix_achat=4_000, prix_vente=5_200,
                    prix_unitaire_achat=4_000, prix_unitaire_vente=5_200,
                    stock_global=80),
            Produit(nom="Café", categorie="denrée", fournisseur="Café Touba",
                    unite_base="kg", contenu_unitaire=1,
                    prix_achat=3_200, prix_vente=4_200,
                    prix_unitaire_achat=3_200, prix_unitaire_vente=4_200,
                    stock_global=50),
        ]
        session.add_all(produits)
        session.flush()

        # Approvisionnement initial des points (déduit du stock global).
        dotations = [
            (point_dakar, produits[0], 10),
            (point_dakar, produits[1], 20),
            (point_dakar, produits[2], 5),
            (point_dakar, produits[3], 100),
            (point_dakar, produits[4], 20),
            (point_dakar, produits[5], 15),
            (point_thies, produits[0], 5),
            (point_thies, produits[1], 10),
            (point_thies, produits[4], 10),
        ]
        for point, produit, qte in dotations:
            produit.stock_global -= qte
            session.add(Inventaire(point_id=point.id, produit_id=produit.id,
                                   quantite=qte))

        session.add(Compte(liquidites=2_000_000))

        # --- Clients ---
        clients = [
            Client(nom="Diop", prenom="Awa", adresse="Médina, Dakar",
                   telephone="77 000 00 01",
                   palier=0, compte_rds=0, valide=True,
                   agent_id=agent.id, point_id=point_dakar.id,
                   quartier_id=medina.id),
            Client(nom="Ba", prenom="Mamadou", adresse="Grand Yoff, Dakar",
                   telephone="77 000 00 02",
                   palier=2, compte_rds=1, valide=True,
                   agent_id=agent.id, point_id=point_dakar.id,
                   quartier_id=grand_yoff.id),
            Client(nom="Ndiaye", prenom="Khady", adresse="Thiès",
                   telephone="77 000 00 03",
                   palier=1, compte_rds=0, valide=False,
                   agent_id=agent.id, point_id=point_thies.id,
                   quartier_id=thies_centre.id),
        ]
        session.add_all(clients)
        session.flush()

        for client in clients:
            utilisateur = Utilisateur(
                username=f"client{client.id}", role="client",
                nom=client.nom, prenom=client.prenom,
            )
            utilisateur.set_password("client123")
            session.add(utilisateur)
            session.flush()
            client.user_id = utilisateur.id

        # --- Facture fournisseur de démonstration (décomposition) ---
        facture = FactureFournisseur(
            fournisseur="Grossiste Marché Castors", reference="FA-2026-001",
            date_facture=date.today(), montant_total=350_000, cree_par=rh.id)
        session.add(facture)
        session.flush()
        session.add(LigneFacture(
            facture_id=facture.id, produit_id=produits[0].id,
            designation="Riz parfumé", conditionnement="10 sacs de 50 kg",
            nombre_colis=10, contenu_par_colis=50, unite_base="kg",
            cout_total=200_000, quantite_base=500,
            prix_unitaire_achat=400, prix_unitaire_vente=500))
        session.add(LigneFacture(
            facture_id=facture.id, produit_id=produits[1].id,
            designation="Huile végétale", conditionnement="10 cartons de 25 sachets",
            nombre_colis=10, contenu_par_colis=25, unite_base="sachet",
            cout_total=150_000, quantite_base=250,
            prix_unitaire_achat=600, prix_unitaire_vente=800))

        # --- Commande de démonstration ---
        commande = Commande(client_id=clients[0].id, point_id=point_dakar.id,
                            statut="en_attente", montant=10_000,
                            cree_par=clients[0].user_id,
                            note="Livraison au point Dakar Centre")
        session.add(commande)
        session.flush()
        session.add(LigneCommande(commande_id=commande.id,
                                  produit_id=produits[3].id, quantite=10,
                                  prix_unitaire=600, montant=6_000))
        session.add(LigneCommande(commande_id=commande.id,
                                  produit_id=produits[5].id, quantite=1,
                                  prix_unitaire=4_000, montant=4_000))

        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_session():
    """Retourne une session SQLAlchemy pour le thread courant."""
    return SessionLocal()
