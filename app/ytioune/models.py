"""Modèle de données opérationnel de Y-Thioune (README §23).

Conventions :
- identifiants texte préfixés (lisibles dans les journaux) ;
- montants en Numeric(14, 2) FCFA, quantités en Numeric(14, 3) (kg, litres, pièces) ;
- dates naïves en UTC ;
- aucune suppression des données métier : on change d'état, on contre-passe.

Les tables de la comptabilité (service indépendant) sont dans ``accounting/models.py``.
"""
from decimal import Decimal

from sqlalchemy import (JSON, Boolean, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text,
                        UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base
from .utils import new_id, utcnow

MONEY = Numeric(14, 2)
QTY = Numeric(14, 3)
ZERO = Decimal("0")


def pk(prefix):
    return mapped_column(String(32), primary_key=True, default=lambda: new_id(prefix))


def created():
    return mapped_column(DateTime, default=utcnow, nullable=False)


def fk(target, nullable=True, index=True):
    return mapped_column(String(32), ForeignKey(target), nullable=nullable, index=index)


# =========================================================================== identité
class User(Base):
    """Compte (authentification) + profil. Rôles et catégorie commerciale sont séparés (§3.1)."""
    __tablename__ = "users"
    id: Mapped[str] = pk("u_")
    email: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    email_verified_at = mapped_column(DateTime, nullable=True)
    pseudo: Mapped[str | None] = mapped_column(String(40), unique=True, nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # pending_activation | active_incomplete | active | suspended | disabled | closed (§3.4)
    state: Mapped[str] = mapped_column(String(24), default="pending_activation", index=True)
    state_reason: Mapped[str] = mapped_column(Text, default="")
    # Catégorie commerciale : direct | transformer | reseller (§7.1)
    commercial_category: Mapped[str] = mapped_column(String(16), default="direct")
    is_owner: Mapped[bool] = mapped_column(Boolean, default=False)  # propriétaire de la plateforme
    # Compte de l'administrateur système « dashwood » : créé au bootstrap, protégé, invisible (socle/sysaccount).
    is_system: Mapped[bool] = mapped_column(Boolean, default=False)
    photo: Mapped[str] = mapped_column(String(255), default="")  # photo de profil (privée : /compte/photo/…)
    first_name: Mapped[str] = mapped_column(String(80), default="")
    last_name: Mapped[str] = mapped_column(String(80), default="")
    address: Mapped[str] = mapped_column(String(255), default="")
    phone: Mapped[str] = mapped_column(String(30), default="")
    phone_verified_at = mapped_column(DateTime, nullable=True)
    created_by_id: Mapped[str | None] = fk("users.id")
    created_at = created()
    last_seen_at = mapped_column(DateTime, nullable=True)
    language: Mapped[str] = mapped_column(String(5), default="fr")  # readme_cons §33
    timezone: Mapped[str] = mapped_column(String(40), default="Africa/Dakar")

    roles = relationship("RoleAssignment", back_populates="user", foreign_keys="RoleAssignment.user_id",
                         lazy="selectin")

    @property
    def display_name(self):
        name = f"{self.first_name} {self.last_name}".strip()
        from .socle import sysaccount
        return sysaccount.display_name(self, name or self.pseudo or self.email)

    @property
    def is_operational(self):
        return self.state == "active"


class ActivationToken(Base):
    __tablename__ = "account_activation_tokens"
    id: Mapped[str] = pk("tok_")
    user_id: Mapped[str] = fk("users.id", nullable=False)
    purpose: Mapped[str] = mapped_column(String(16))  # activation | reset
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at = mapped_column(DateTime, nullable=False)
    used_at = mapped_column(DateTime, nullable=True)
    created_by_id: Mapped[str | None] = fk("users.id")
    created_at = created()


class PhoneVerification(Base):
    __tablename__ = "phone_verifications"
    id: Mapped[str] = pk("otp_")
    user_id: Mapped[str] = fk("users.id", nullable=False)
    phone: Mapped[str] = mapped_column(String(30))
    code_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(12), default="pending")  # pending|verified|expired|failed
    # Canal d'envoi du code : whatsapp | sms | email | dev. « email » ne prouve pas la possession du numéro
    # (repli temporaire) : ces vérifications peuvent être redemandées par WhatsApp.
    channel: Mapped[str] = mapped_column(String(12), default="")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    expires_at = mapped_column(DateTime, nullable=False)
    verified_at = mapped_column(DateTime, nullable=True)
    created_at = created()


class RoleAssignment(Base):
    """Rôle organisationnel limité à un périmètre territorial (§3.1, §21.2)."""
    __tablename__ = "user_roles"
    id: Mapped[str] = pk("ra_")
    user_id: Mapped[str] = fk("users.id", nullable=False)
    role: Mapped[str] = mapped_column(String(24), index=True)
    scope_type: Mapped[str] = mapped_column(String(12))  # global|department|commune|quartier|point
    scope_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(20), default="active")  # pending_validation|active|revoked
    granted_by_id: Mapped[str | None] = fk("users.id")
    expires_at = mapped_column(DateTime, nullable=True)  # rôle temporaire (readme_cons §21)
    validated_by_id: Mapped[str | None] = fk("users.id")
    # Compte secrétaire : rôle délégué par un responsable (« boss ») ; mêmes droits, tant que le rôle source vit.
    delegate_of_id: Mapped[str | None] = fk("users.id")
    delegated_from_id: Mapped[str | None] = fk("user_roles.id")  # None : délégation du propriétaire (is_owner)
    started_at = created()
    ended_at = mapped_column(DateTime, nullable=True)

    user = relationship("User", back_populates="roles", foreign_keys=[user_id])


class AccountStateHistory(Base):
    __tablename__ = "account_state_history"
    id: Mapped[str] = pk("ash_")
    user_id: Mapped[str] = fk("users.id", nullable=False)
    old_state: Mapped[str] = mapped_column(String(24))
    new_state: Mapped[str] = mapped_column(String(24))
    actor_id: Mapped[str | None] = fk("users.id")
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at = created()

    actor = relationship("User", foreign_keys=[actor_id])


# =========================================================================== organisation
class Department(Base):
    __tablename__ = "departments"
    id: Mapped[str] = pk("dep_")
    name: Mapped[str] = mapped_column(String(120), unique=True)
    code: Mapped[str] = mapped_column(String(12), unique=True)
    created_at = created()
    communes = relationship("Commune", back_populates="department", order_by="Commune.name")


class Commune(Base):
    __tablename__ = "communes"
    __table_args__ = (UniqueConstraint("department_id", "name"),)
    id: Mapped[str] = pk("com_")
    department_id: Mapped[str] = fk("departments.id", nullable=False)
    name: Mapped[str] = mapped_column(String(120))
    code: Mapped[str] = mapped_column(String(12), unique=True)
    created_at = created()
    department = relationship("Department", back_populates="communes")
    quartiers = relationship("Quartier", back_populates="commune", order_by="Quartier.name")


class Quartier(Base):
    __tablename__ = "neighborhoods"
    __table_args__ = (UniqueConstraint("commune_id", "name"),)
    id: Mapped[str] = pk("qr_")
    commune_id: Mapped[str] = fk("communes.id", nullable=False)
    name: Mapped[str] = mapped_column(String(120))
    code: Mapped[str] = mapped_column(String(12), unique=True)
    created_at = created()
    commune = relationship("Commune", back_populates="quartiers")
    points = relationship("Point", back_populates="quartier", order_by="Point.name")


class Point(Base):
    """Point de distribution : point de retrait et, si stock présent, point de vente (§2.1)."""
    __tablename__ = "distribution_points"
    id: Mapped[str] = pk("pt_")
    quartier_id: Mapped[str] = fk("neighborhoods.id", nullable=False)
    code: Mapped[str] = mapped_column(String(16), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    address: Mapped[str] = mapped_column(String(255), default="")
    phone: Mapped[str] = mapped_column(String(30), default="")
    wave_account: Mapped[str] = mapped_column(String(40), default="")
    orange_money_account: Mapped[str] = mapped_column(String(40), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    photo: Mapped[str] = mapped_column(String(255), default="")  # photo du point (publique, /media/points/…)
    created_at = created()
    quartier = relationship("Quartier", back_populates="points")


class Affiliation(Base):
    """Rattachement d'un client à un point, avec historique (§3.2)."""
    __tablename__ = "customer_point_affiliations"
    id: Mapped[str] = pk("aff_")
    customer_id: Mapped[str] = fk("users.id", nullable=False)
    point_id: Mapped[str] = fk("distribution_points.id", nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    initial: Mapped[bool] = mapped_column(Boolean, default=False)
    started_at = created()
    ended_at = mapped_column(DateTime, nullable=True)
    created_by_id: Mapped[str | None] = fk("users.id")
    reason: Mapped[str] = mapped_column(String(255), default="")
    point = relationship("Point")
    customer = relationship("User", foreign_keys=[customer_id])


# =========================================================================== catalogue
class Unit(Base):
    __tablename__ = "product_units"
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    label: Mapped[str] = mapped_column(String(40))
    dimension: Mapped[str] = mapped_column(String(8))  # mass | volume | count


class ProductFamily(Base):
    __tablename__ = "product_families"
    id: Mapped[str] = pk("fam_")
    name: Mapped[str] = mapped_column(String(120), unique=True)
    category: Mapped[str] = mapped_column(String(80), default="")
    created_at = created()
    products = relationship("Product", back_populates="family", order_by="Product.name")


class Product(Base):
    """Référence commerciale (variante) : un format = une référence (§4.2)."""
    __tablename__ = "products"
    id: Mapped[str] = pk("prd_")
    family_id: Mapped[str | None] = fk("product_families.id")
    name: Mapped[str] = mapped_column(String(160))
    sku: Mapped[str] = mapped_column(String(32), unique=True)
    qr_token: Mapped[str] = mapped_column(String(24), unique=True)
    barcode: Mapped[str | None] = mapped_column(String(32), unique=True, nullable=True)
    description: Mapped[str] = mapped_column(Text, default="")
    image: Mapped[str] = mapped_column(String(255), default="")
    # Analyse par l'IA de Y-GPU (proposition d'aide à la décision, jamais une décision) : socle.ai_review
    ai_review: Mapped[dict] = mapped_column(JSON, default=dict)
    stock_unit: Mapped[str] = mapped_column(String(16), ForeignKey("product_units.code"))
    sale_unit: Mapped[str] = mapped_column(String(16), ForeignKey("product_units.code"))
    sale_factor: Mapped[Decimal] = mapped_column(QTY, default=Decimal("1"))  # unités de stock par unité de vente
    direct_price: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)
    transformer_price: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)
    reseller_price: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)
    avg_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=ZERO)  # coût moyen pondéré / unité de stock
    available: Mapped[bool] = mapped_column(Boolean, default=True)  # disponibilité commerciale
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    # Produit générique (modèle : nom + unité) tant qu'aucun stock n'est entré ; devient un produit réel, visible au
    # catalogue, à la première entrée de stock (facture d'achat validée, conditionnement, ajustement).
    realized_at = mapped_column(DateTime, nullable=True)
    created_at = created()
    updated_at = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    family = relationship("ProductFamily", back_populates="products")

    @property
    def is_generic(self):
        return self.realized_at is None
    packagings = relationship("Packaging", back_populates="product", order_by="Packaging.factor")

    def price_for(self, category):
        return {"transformer": self.transformer_price, "reseller": self.reseller_price}.get(category, self.direct_price)


class Packaging(Base):
    """Conditionnement d'achat avec son facteur explicite (§5.2, §5.3)."""
    __tablename__ = "product_packaging"
    __table_args__ = (UniqueConstraint("product_id", "name"),)
    id: Mapped[str] = pk("pkg_")
    product_id: Mapped[str] = fk("products.id", nullable=False)
    name: Mapped[str] = mapped_column(String(60))  # ex. « Sac 50 kg »
    factor: Mapped[Decimal] = mapped_column(QTY)  # unités de stock par conditionnement
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    product = relationship("Product", back_populates="packagings")


class ConversionRule(Base):
    """Règle explicite de conditionnement / transformation entre deux références (§4.2, §5.3)."""
    __tablename__ = "unit_conversions"
    id: Mapped[str] = pk("cvr_")
    from_product_id: Mapped[str] = fk("products.id", nullable=False)
    to_product_id: Mapped[str] = fk("products.id", nullable=False)
    from_quantity: Mapped[Decimal] = mapped_column(QTY)
    to_quantity: Mapped[Decimal] = mapped_column(QTY)
    note: Mapped[str] = mapped_column(String(255), default="")
    from_product = relationship("Product", foreign_keys=[from_product_id])
    to_product = relationship("Product", foreign_keys=[to_product_id])


class PriceHistory(Base):
    __tablename__ = "product_price_history"
    id: Mapped[str] = pk("ph_")
    product_id: Mapped[str] = fk("products.id", nullable=False)
    category: Mapped[str] = mapped_column(String(16))
    old_price: Mapped[Decimal] = mapped_column(MONEY)
    new_price: Mapped[Decimal] = mapped_column(MONEY)
    effective_at = created()
    actor_id: Mapped[str | None] = fk("users.id")
    reason: Mapped[str] = mapped_column(String(255), default="")
    actor = relationship("User")


# =========================================================================== approvisionnement
class Supplier(Base):
    __tablename__ = "suppliers"
    id: Mapped[str] = pk("sup_")
    name: Mapped[str] = mapped_column(String(160))
    phone: Mapped[str] = mapped_column(String(30), default="")
    email: Mapped[str] = mapped_column(String(160), default="")
    address: Mapped[str] = mapped_column(String(255), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at = created()


class CashAdvance(Base):
    """Retrait d'argent à justifier (ex. 300 000 FCFA pour acheter des marchandises, §16.3)."""
    __tablename__ = "cash_advances"
    id: Mapped[str] = pk("adv_")
    number: Mapped[str] = mapped_column(String(24), unique=True)
    department_id: Mapped[str | None] = fk("departments.id")
    beneficiary_id: Mapped[str] = fk("users.id", nullable=False)
    source: Mapped[str] = mapped_column(String(16))  # caisse_centrale | banque | wave
    amount: Mapped[Decimal] = mapped_column(MONEY)
    purpose: Mapped[str] = mapped_column(Text)
    planned_supplier_id: Mapped[str | None] = fk("suppliers.id")
    proof: Mapped[str] = mapped_column(String(255), default="")
    status: Mapped[str] = mapped_column(String(12), default="open")  # requested | open | settled | rejected
    approved_by_id: Mapped[str | None] = fk("users.id")
    approved_at = mapped_column(DateTime, nullable=True)
    decision_note: Mapped[str] = mapped_column(Text, default="")
    amount_used: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)
    amount_returned: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)
    created_by_id: Mapped[str | None] = fk("users.id")
    created_at = created()
    settled_at = mapped_column(DateTime, nullable=True)
    beneficiary = relationship("User", foreign_keys=[beneficiary_id])
    planned_supplier = relationship("Supplier")

    @property
    def remaining(self):
        return (self.amount or ZERO) - (self.amount_used or ZERO) - (self.amount_returned or ZERO)


class PurchaseInvoice(Base):
    __tablename__ = "purchase_invoices"
    id: Mapped[str] = pk("pi_")
    number: Mapped[str] = mapped_column(String(24), unique=True)
    supplier_id: Mapped[str | None] = fk("suppliers.id")  # choisi sur la facture ; obligatoire à la validation
    location_id: Mapped[str] = fk("stock_locations.id", nullable=False)
    invoice_date = mapped_column(Date, nullable=False)
    supplier_reference: Mapped[str] = mapped_column(String(60), default="")
    # draft → submitted (soumise au propriétaire) → validated (autorisée : stock chargé) | cancelled
    status: Mapped[str] = mapped_column(String(12), default="draft")
    notes: Mapped[str] = mapped_column(Text, default="")
    submitted_by_id: Mapped[str | None] = fk("users.id")
    submitted_at = mapped_column(DateTime, nullable=True)
    decision_note: Mapped[str] = mapped_column(Text, default="")
    goods_total: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)
    expenses_total: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)
    total: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)
    amount_paid: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)
    documents: Mapped[list] = mapped_column(JSON, default=list)
    # Analyse par l'IA de Y-GPU (proposition d'aide à la décision, jamais une décision) : socle.ai_review
    ai_review: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by_id: Mapped[str | None] = fk("users.id")
    validated_by_id: Mapped[str | None] = fk("users.id")
    validated_at = mapped_column(DateTime, nullable=True)
    created_at = created()

    supplier = relationship("Supplier")
    location = relationship("StockLocation")
    lines = relationship("PurchaseLine", back_populates="invoice", order_by="PurchaseLine.position",
                         cascade="all, delete-orphan")
    expenses = relationship("PurchaseExpense", back_populates="invoice", cascade="all, delete-orphan")


class PurchaseLine(Base):
    __tablename__ = "purchase_invoice_lines"
    id: Mapped[str] = pk("pil_")
    invoice_id: Mapped[str] = fk("purchase_invoices.id", nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=0)
    product_id: Mapped[str] = fk("products.id", nullable=False)
    packaging_label: Mapped[str] = mapped_column(String(60))
    pack_count: Mapped[Decimal] = mapped_column(QTY)
    qty_per_pack: Mapped[Decimal] = mapped_column(QTY)
    total_qty: Mapped[Decimal] = mapped_column(QTY)  # en unité de stock
    price_per_pack: Mapped[Decimal] = mapped_column(MONEY)
    line_total: Mapped[Decimal] = mapped_column(MONEY)
    allocated_expenses: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=ZERO)  # par unité de stock, frais inclus
    new_direct_price: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    new_transformer_price: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    new_reseller_price: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    lot_ref: Mapped[str] = mapped_column(String(40), default="")
    notes: Mapped[str] = mapped_column(String(255), default="")
    sale_unit: Mapped[str] = mapped_column(String(16), default="")  # unité de vente déclarée sur la ligne
    invoice = relationship("PurchaseInvoice", back_populates="lines")
    product = relationship("Product")


class PurchaseExpense(Base):
    __tablename__ = "purchase_expenses"
    id: Mapped[str] = pk("pex_")
    invoice_id: Mapped[str] = fk("purchase_invoices.id", nullable=False)
    kind: Mapped[str] = mapped_column(String(16))  # transport | manutention | conditionnement | autre
    label: Mapped[str] = mapped_column(String(120), default="")
    amount: Mapped[Decimal] = mapped_column(MONEY)
    invoice = relationship("PurchaseInvoice", back_populates="expenses")


class Lot(Base):
    __tablename__ = "purchase_lots"
    id: Mapped[str] = pk("lot_")
    product_id: Mapped[str] = fk("products.id", nullable=False)
    purchase_line_id: Mapped[str | None] = fk("purchase_invoice_lines.id")
    lot_ref: Mapped[str] = mapped_column(String(40))
    quantity: Mapped[Decimal] = mapped_column(QTY)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    supplier_id: Mapped[str | None] = fk("suppliers.id")
    # Prix de vente propres au lot (par unité de vente) : vendu en premier tant qu'il en reste (FIFO).
    direct_price: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    transformer_price: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    reseller_price: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    received_at = created()
    product = relationship("Product")

    def price_for(self, category):
        value = getattr(self, {"transformer": "transformer_price", "reseller": "reseller_price"}.get(
            category, "direct_price"))
        return value if value is not None and value > 0 else self.product.price_for(category)


class LotBalance(Base):
    """Quantité d'un lot dans un emplacement (unité de stock) : les sorties consomment le plus ancien d'abord."""
    __tablename__ = "lot_balances"
    location_id: Mapped[str] = mapped_column(String(32), ForeignKey("stock_locations.id"), primary_key=True)
    lot_id: Mapped[str] = mapped_column(String(32), ForeignKey("purchase_lots.id"), primary_key=True)
    product_id: Mapped[str] = mapped_column(String(32), ForeignKey("products.id"), index=True)
    quantity: Mapped[Decimal] = mapped_column(QTY, default=ZERO)
    lot = relationship("Lot")


class SupplierPayment(Base):
    __tablename__ = "supplier_payments"
    id: Mapped[str] = pk("spay_")
    invoice_id: Mapped[str] = fk("purchase_invoices.id", nullable=False)
    amount: Mapped[Decimal] = mapped_column(MONEY)
    source: Mapped[str] = mapped_column(String(16))  # caisse_centrale | banque | wave | avance
    cash_advance_id: Mapped[str | None] = fk("cash_advances.id")
    reference: Mapped[str] = mapped_column(String(80), default="")
    actor_id: Mapped[str | None] = fk("users.id")
    created_at = created()


# =========================================================================== stocks
class StockLocation(Base):
    """Emplacement : stock central (département), point, commerçant, transit (§8.1)."""
    __tablename__ = "stock_locations"
    id: Mapped[str] = pk("loc_")
    # central (département) → commune → quartier → point (à la commande) ; merchant ; transit
    kind: Mapped[str] = mapped_column(String(10), index=True)
    name: Mapped[str] = mapped_column(String(160))
    department_id: Mapped[str | None] = fk("departments.id")
    commune_id: Mapped[str | None] = fk("communes.id")
    quartier_id: Mapped[str | None] = fk("neighborhoods.id")
    point_id: Mapped[str | None] = fk("distribution_points.id")
    merchant_id: Mapped[str | None] = fk("merchants.id")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at = created()
    point = relationship("Point")
    department = relationship("Department")


class StockBalance(Base):
    """Solde dérivé des mouvements (reconstructible, §8.3) ; verrouillé ligne par ligne."""
    __tablename__ = "stock_balances"
    location_id: Mapped[str] = mapped_column(String(32), ForeignKey("stock_locations.id"), primary_key=True)
    product_id: Mapped[str] = mapped_column(String(32), ForeignKey("products.id"), primary_key=True)
    quantity: Mapped[Decimal] = mapped_column(QTY, default=ZERO)
    reserved: Mapped[Decimal] = mapped_column(QTY, default=ZERO)
    product = relationship("Product")
    location = relationship("StockLocation")

    @property
    def available(self):
        return (self.quantity or ZERO) - (self.reserved or ZERO)


class StockMovement(Base):
    """Mouvement immuable. Source et/ou destination selon le type (§8.2)."""
    __tablename__ = "stock_movements"
    id: Mapped[str] = pk("mv_")
    product_id: Mapped[str] = fk("products.id", nullable=False)
    quantity: Mapped[Decimal] = mapped_column(QTY)  # toujours > 0, en unité de stock
    source_id: Mapped[str | None] = fk("stock_locations.id")
    destination_id: Mapped[str | None] = fk("stock_locations.id")
    kind: Mapped[str] = mapped_column(String(20), index=True)
    lot_id: Mapped[str | None] = fk("purchase_lots.id")
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=ZERO)
    reference_type: Mapped[str] = mapped_column(String(24), default="")
    reference_id: Mapped[str] = mapped_column(String(32), default="")
    reason: Mapped[str] = mapped_column(String(255), default="")
    status: Mapped[str] = mapped_column(String(12), default="validated")
    actor_id: Mapped[str | None] = fk("users.id")
    idempotency_key: Mapped[str | None] = mapped_column(String(80), unique=True, nullable=True)
    created_at = created()
    product = relationship("Product")
    source = relationship("StockLocation", foreign_keys=[source_id])
    destination = relationship("StockLocation", foreign_keys=[destination_id])
    actor = relationship("User")


class StockReservation(Base):
    __tablename__ = "stock_reservations"
    id: Mapped[str] = pk("rsv_")
    order_id: Mapped[str] = fk("orders.id", nullable=False)
    product_id: Mapped[str] = fk("products.id", nullable=False)
    location_id: Mapped[str] = fk("stock_locations.id", nullable=False)
    quantity: Mapped[Decimal] = mapped_column(QTY)
    status: Mapped[str] = mapped_column(String(12), default="active")  # active | consumed | released
    created_at = created()


class Transfer(Base):
    __tablename__ = "stock_transfers"
    id: Mapped[str] = pk("tr_")
    number: Mapped[str] = mapped_column(String(24), unique=True)
    source_id: Mapped[str] = fk("stock_locations.id", nullable=False)
    destination_id: Mapped[str] = fk("stock_locations.id", nullable=False)
    status: Mapped[str] = mapped_column(String(12), default="in_transit")  # in_transit | received | cancelled
    order_id: Mapped[str | None] = fk("orders.id")
    allocation_id: Mapped[str | None] = fk("merchant_allocations.id")
    note: Mapped[str] = mapped_column(String(255), default="")
    transport: Mapped[str] = mapped_column(String(40), default="")  # comment : moyen d'acheminement
    carrier: Mapped[str] = mapped_column(String(120), default="")  # par qui (chauffeur, transporteur…)
    request_id: Mapped[str | None] = fk("stock_requests.id")
    created_by_id: Mapped[str | None] = fk("users.id")
    received_by_id: Mapped[str | None] = fk("users.id")
    created_at = created()
    received_at = mapped_column(DateTime, nullable=True)
    source = relationship("StockLocation", foreign_keys=[source_id])
    destination = relationship("StockLocation", foreign_keys=[destination_id])
    lines = relationship("TransferLine", back_populates="transfer", cascade="all, delete-orphan")
    created_by = relationship("User", foreign_keys=[created_by_id])
    received_by = relationship("User", foreign_keys=[received_by_id])


class StockRequest(Base):
    """Demande de réassort d'un niveau inférieur (commune, quartier) à son niveau supérieur."""
    __tablename__ = "stock_requests"
    id: Mapped[str] = pk("srq_")
    number: Mapped[str] = mapped_column(String(24), unique=True)
    requester_location_id: Mapped[str] = fk("stock_locations.id", nullable=False)
    supplier_location_id: Mapped[str] = fk("stock_locations.id", nullable=False)
    items: Mapped[list] = mapped_column(JSON, default=list)  # [{product_id, quantity}]
    note: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="pending")  # pending | fulfilled | rejected
    requested_by_id: Mapped[str | None] = fk("users.id")
    decided_by_id: Mapped[str | None] = fk("users.id")
    decided_at = mapped_column(DateTime, nullable=True)
    decision_note: Mapped[str] = mapped_column(Text, default="")
    created_at = created()
    requester = relationship("StockLocation", foreign_keys=[requester_location_id])
    supplier = relationship("StockLocation", foreign_keys=[supplier_location_id])
    requested_by = relationship("User", foreign_keys=[requested_by_id])


class TransferLine(Base):
    __tablename__ = "stock_transfer_lines"
    id: Mapped[str] = pk("trl_")
    transfer_id: Mapped[str] = fk("stock_transfers.id", nullable=False)
    product_id: Mapped[str] = fk("products.id", nullable=False)
    quantity: Mapped[Decimal] = mapped_column(QTY)
    received_quantity: Mapped[Decimal | None] = mapped_column(QTY, nullable=True)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=ZERO)
    transfer = relationship("Transfer", back_populates="lines")
    product = relationship("Product")


class InventoryCount(Base):
    __tablename__ = "stock_inventories"
    id: Mapped[str] = pk("inv_")
    number: Mapped[str] = mapped_column(String(24), unique=True)
    location_id: Mapped[str] = fk("stock_locations.id", nullable=False)
    status: Mapped[str] = mapped_column(String(12), default="open")  # open | validated | cancelled
    responsible_id: Mapped[str] = fk("users.id", nullable=False)
    participants: Mapped[str] = mapped_column(String(255), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    created_at = created()
    validated_at = mapped_column(DateTime, nullable=True)
    validated_by_id: Mapped[str | None] = fk("users.id")
    location = relationship("StockLocation")
    responsible = relationship("User", foreign_keys=[responsible_id])
    lines = relationship("InventoryLine", back_populates="count", cascade="all, delete-orphan")


class InventoryLine(Base):
    __tablename__ = "stock_inventory_lines"
    id: Mapped[str] = pk("invl_")
    count_id: Mapped[str] = fk("stock_inventories.id", nullable=False)
    product_id: Mapped[str] = fk("products.id", nullable=False)
    theoretical: Mapped[Decimal] = mapped_column(QTY)
    counted: Mapped[Decimal | None] = mapped_column(QTY, nullable=True)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=ZERO)
    reason: Mapped[str] = mapped_column(String(255), default="")
    count = relationship("InventoryCount", back_populates="lines")
    product = relationship("Product")

    @property
    def difference(self):
        return None if self.counted is None else self.counted - self.theoretical


# =========================================================================== commandes / ventes
class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (UniqueConstraint("user_id", "product_id"),)
    id: Mapped[str] = pk("ci_")
    user_id: Mapped[str] = fk("users.id", nullable=False)
    product_id: Mapped[str] = fk("products.id", nullable=False)
    quantity: Mapped[Decimal] = mapped_column(QTY)
    product = relationship("Product")


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[str] = pk("ord_")
    number: Mapped[str] = mapped_column(String(24), unique=True)
    customer_id: Mapped[str] = fk("users.id", nullable=False)
    point_id: Mapped[str] = fk("distribution_points.id", nullable=False)
    category: Mapped[str] = mapped_column(String(16))  # catégorie figée à la validation
    status: Mapped[str] = mapped_column(String(20), default="submitted", index=True)
    total: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)
    note: Mapped[str] = mapped_column(Text, default="")
    source_location_id: Mapped[str | None] = fk("stock_locations.id")
    sale_id: Mapped[str | None] = fk("sales.id")
    idempotency_key: Mapped[str | None] = mapped_column(String(80), unique=True, nullable=True)
    created_at = created()
    updated_at = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    customer = relationship("User", foreign_keys=[customer_id])
    point = relationship("Point")
    lines = relationship("OrderLine", back_populates="order", cascade="all, delete-orphan")
    history = relationship("OrderStatusHistory", back_populates="order", order_by="OrderStatusHistory.created_at")


class OrderLine(Base):
    __tablename__ = "order_items"
    id: Mapped[str] = pk("ol_")
    order_id: Mapped[str] = fk("orders.id", nullable=False)
    product_id: Mapped[str] = fk("products.id", nullable=False)
    name: Mapped[str] = mapped_column(String(160))
    quantity: Mapped[Decimal] = mapped_column(QTY)  # unités de vente
    unit_price: Mapped[Decimal] = mapped_column(MONEY)  # prix figé à la commande (§7.3)
    line_total: Mapped[Decimal] = mapped_column(MONEY)
    order = relationship("Order", back_populates="lines")
    product = relationship("Product")


class OrderStatusHistory(Base):
    __tablename__ = "order_status_history"
    id: Mapped[str] = pk("osh_")
    order_id: Mapped[str] = fk("orders.id", nullable=False)
    old_status: Mapped[str] = mapped_column(String(20))
    new_status: Mapped[str] = mapped_column(String(20))
    actor_id: Mapped[str | None] = fk("users.id")
    note: Mapped[str] = mapped_column(String(255), default="")
    created_at = created()
    order = relationship("Order", back_populates="history")
    actor = relationship("User")


class Sale(Base):
    __tablename__ = "sales"
    id: Mapped[str] = pk("sal_")
    number: Mapped[str] = mapped_column(String(24), unique=True)
    channel: Mapped[str] = mapped_column(String(12))  # point | order | merchant
    location_id: Mapped[str] = fk("stock_locations.id", nullable=False)
    point_id: Mapped[str | None] = fk("distribution_points.id")
    merchant_id: Mapped[str | None] = fk("merchants.id")
    order_id: Mapped[str | None] = fk("orders.id")
    customer_id: Mapped[str | None] = fk("users.id")
    customer_name: Mapped[str] = mapped_column(String(120), default="")
    customer_phone: Mapped[str] = mapped_column(String(30), default="")
    category: Mapped[str] = mapped_column(String(16), default="direct")
    subtotal: Mapped[Decimal] = mapped_column(MONEY)
    discount: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)
    total: Mapped[Decimal] = mapped_column(MONEY)
    cost_total: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)
    amount_paid: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)
    payment_status: Mapped[str] = mapped_column(String(12), default="unpaid")  # unpaid | partial | paid
    status: Mapped[str] = mapped_column(String(12), default="completed")  # completed | cancelled
    idempotency_key: Mapped[str | None] = mapped_column(String(80), unique=True, nullable=True)
    created_by_id: Mapped[str | None] = fk("users.id")
    created_at = created()
    lines = relationship("SaleLine", back_populates="sale", cascade="all, delete-orphan")
    point = relationship("Point")
    customer = relationship("User", foreign_keys=[customer_id])
    seller = relationship("User", foreign_keys=[created_by_id])
    invoice = relationship("SalesInvoice", back_populates="sale", uselist=False)


class SaleLine(Base):
    __tablename__ = "sale_items"
    id: Mapped[str] = pk("sl_")
    sale_id: Mapped[str] = fk("sales.id", nullable=False)
    product_id: Mapped[str] = fk("products.id", nullable=False)
    name: Mapped[str] = mapped_column(String(160))
    quantity: Mapped[Decimal] = mapped_column(QTY)  # unités de vente
    unit_price: Mapped[Decimal] = mapped_column(MONEY)
    line_total: Mapped[Decimal] = mapped_column(MONEY)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=ZERO)  # par unité de vente
    sale = relationship("Sale", back_populates="lines")
    product = relationship("Product")


class SalesInvoice(Base):
    __tablename__ = "sales_invoices"
    id: Mapped[str] = pk("si_")
    number: Mapped[str] = mapped_column(String(24), unique=True)
    sale_id: Mapped[str] = fk("sales.id", nullable=False)
    status: Mapped[str] = mapped_column(String(12), default="issued")  # issued | paid | cancelled
    access_token: Mapped[str] = mapped_column(String(64), unique=True)
    issued_at = created()
    sale = relationship("Sale", back_populates="invoice")
    events = relationship("InvoiceEvent", order_by="InvoiceEvent.created_at")


class InvoiceEvent(Base):
    """Historique distinct de la facture : émise, envoyée, payée, annulée (§12.5)."""
    __tablename__ = "sales_invoice_events"
    id: Mapped[str] = pk("ie_")
    invoice_id: Mapped[str] = fk("sales_invoices.id", nullable=False)
    kind: Mapped[str] = mapped_column(String(16))
    detail: Mapped[str] = mapped_column(String(255), default="")
    actor_id: Mapped[str | None] = fk("users.id")
    created_at = created()


# =========================================================================== paiements / caisse
class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (UniqueConstraint("method", "transaction_ref", name="uq_payment_transaction"),)
    id: Mapped[str] = pk("pay_")
    reference: Mapped[str] = mapped_column(String(24), unique=True)
    purpose: Mapped[str] = mapped_column(String(20))  # sale | order | merchant_repayment | credit_repayment
    point_id: Mapped[str | None] = fk("distribution_points.id")
    order_id: Mapped[str | None] = fk("orders.id")
    sale_id: Mapped[str | None] = fk("sales.id")
    merchant_id: Mapped[str | None] = fk("merchants.id")
    loan_id: Mapped[str | None] = fk("credit_loans.id")
    payer_id: Mapped[str | None] = fk("users.id")
    amount: Mapped[Decimal] = mapped_column(MONEY)
    method: Mapped[str] = mapped_column(String(16))  # cash | wave | orange_money | credit
    # initiated | pending | under_review | confirmed | refused | cancelled | refunded (§10.2)
    status: Mapped[str] = mapped_column(String(14), default="initiated", index=True)
    transaction_ref: Mapped[str | None] = mapped_column(String(80), nullable=True)
    destination_account: Mapped[str] = mapped_column(String(40), default="")
    proof: Mapped[str] = mapped_column(String(255), default="")
    cash_session_id: Mapped[str | None] = fk("point_cash_sessions.id")
    refunded_amount: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)
    created_by_id: Mapped[str | None] = fk("users.id")
    confirmed_by_id: Mapped[str | None] = fk("users.id")
    confirmed_at = mapped_column(DateTime, nullable=True)
    note: Mapped[str] = mapped_column(String(255), default="")
    created_at = created()
    point = relationship("Point")
    created_by = relationship("User", foreign_keys=[created_by_id])
    events = relationship("PaymentEvent", order_by="PaymentEvent.created_at")


class PaymentEvent(Base):
    __tablename__ = "payment_confirmations"
    id: Mapped[str] = pk("pe_")
    payment_id: Mapped[str] = fk("payments.id", nullable=False)
    event_key: Mapped[str] = mapped_column(String(120), unique=True)
    status: Mapped[str] = mapped_column(String(14))
    source: Mapped[str] = mapped_column(String(16))  # webhook | review | point | system
    actor_id: Mapped[str | None] = fk("users.id")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at = created()


class Refund(Base):
    __tablename__ = "refunds"
    id: Mapped[str] = pk("rf_")
    payment_id: Mapped[str] = fk("payments.id", nullable=False)
    amount: Mapped[Decimal] = mapped_column(MONEY)
    reason: Mapped[str] = mapped_column(String(255))
    actor_id: Mapped[str | None] = fk("users.id")
    idempotency_key: Mapped[str] = mapped_column(String(80), unique=True)
    created_at = created()


class CashSession(Base):
    """Journal de caisse quotidien d'un point (§11)."""
    __tablename__ = "point_cash_sessions"
    __table_args__ = (UniqueConstraint("point_id", "day"),)
    id: Mapped[str] = pk("cs_")
    point_id: Mapped[str] = fk("distribution_points.id", nullable=False)
    day = mapped_column(Date, nullable=False)
    # open | submitted | closed | discrepancy
    status: Mapped[str] = mapped_column(String(12), default="open")
    opening_balance: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)
    expected: Mapped[dict] = mapped_column(JSON, default=dict)  # par moyen de paiement
    declared: Mapped[dict] = mapped_column(JSON, default=dict)  # reversé par le responsable de point
    received: Mapped[dict] = mapped_column(JSON, default=dict)  # reçu par le responsable de quartier
    discrepancy: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)
    comment: Mapped[str] = mapped_column(Text, default="")
    submitted_by_id: Mapped[str | None] = fk("users.id")
    submitted_at = mapped_column(DateTime, nullable=True)
    closed_by_id: Mapped[str | None] = fk("users.id")
    closed_at = mapped_column(DateTime, nullable=True)
    created_at = created()
    point = relationship("Point")
    submitted_by = relationship("User", foreign_keys=[submitted_by_id])
    closed_by = relationship("User", foreign_keys=[closed_by_id])


class Expense(Base):
    """Dépense autorisée (point ou siège), toujours affectée et justifiée (§16.3)."""
    __tablename__ = "expenses"
    id: Mapped[str] = pk("exp_")
    point_id: Mapped[str | None] = fk("distribution_points.id")
    department_id: Mapped[str | None] = fk("departments.id")
    category: Mapped[str] = mapped_column(String(24))
    label: Mapped[str] = mapped_column(String(160))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    source: Mapped[str] = mapped_column(String(16))  # caisse_point | caisse_centrale | banque | wave | avance
    cash_advance_id: Mapped[str | None] = fk("cash_advances.id")
    proof: Mapped[str] = mapped_column(String(255), default="")
    actor_id: Mapped[str | None] = fk("users.id")
    created_at = created()
    actor = relationship("User")


# =========================================================================== commerçants
class Merchant(Base):
    __tablename__ = "merchants"
    id: Mapped[str] = pk("mer_")
    user_id: Mapped[str] = fk("users.id", nullable=False)
    kind: Mapped[str] = mapped_column(String(12))  # reseller | transformer
    business_name: Mapped[str] = mapped_column(String(160))
    photo: Mapped[str] = mapped_column(String(255), default="")  # photo du commerce (privée)
    activity: Mapped[str] = mapped_column(String(120), default="")
    address: Mapped[str] = mapped_column(String(255), default="")
    quartier_id: Mapped[str] = fk("neighborhoods.id", nullable=False)
    contact_point_id: Mapped[str | None] = fk("distribution_points.id")
    status: Mapped[str] = mapped_column(String(12), default="active")  # active | suspended | closed
    current_limit: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)
    on_time_streak: Mapped[int] = mapped_column(Integer, default=0)
    created_by_id: Mapped[str | None] = fk("users.id")
    created_at = created()
    user = relationship("User", foreign_keys=[user_id])
    quartier = relationship("Quartier")
    contracts = relationship("MerchantContract", back_populates="merchant", order_by="MerchantContract.created_at")


class MerchantContract(Base):
    __tablename__ = "merchant_contracts"
    id: Mapped[str] = pk("mc_")
    merchant_id: Mapped[str] = fk("merchants.id", nullable=False)
    regime: Mapped[str] = mapped_column(String(12))  # credit_sale (A) | consignment (B)
    initial_amount: Mapped[Decimal] = mapped_column(MONEY)  # négocié individuellement (§13.3)
    payment_terms_days: Mapped[int] = mapped_column(Integer)
    loss_policy: Mapped[str] = mapped_column(String(12), default="merchant")  # merchant | company
    conditions: Mapped[str] = mapped_column(Text, default="")
    document: Mapped[str] = mapped_column(String(255), default="")
    # Analyse par l'IA de Y-GPU (proposition d'aide à la décision, jamais une décision) : socle.ai_review
    ai_review: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(12), default="active")  # active | ended
    signed_at = mapped_column(Date, nullable=True)
    created_by_id: Mapped[str | None] = fk("users.id")
    created_at = created()
    merchant = relationship("Merchant", back_populates="contracts")


class AllocationRequest(Base):
    __tablename__ = "merchant_allocation_requests"
    id: Mapped[str] = pk("mar_")
    merchant_id: Mapped[str] = fk("merchants.id", nullable=False)
    items: Mapped[list] = mapped_column(JSON, default=list)  # [{product_id, quantity}]
    note: Mapped[str] = mapped_column(Text, default="")
    transmitted_by_id: Mapped[str | None] = fk("users.id")  # responsable de point
    status: Mapped[str] = mapped_column(String(12), default="pending")  # pending | approved | rejected
    reviewed_by_id: Mapped[str | None] = fk("users.id")
    reviewed_at = mapped_column(DateTime, nullable=True)
    decision_note: Mapped[str] = mapped_column(Text, default="")
    created_at = created()
    merchant = relationship("Merchant")


class Allocation(Base):
    """Mise à disposition de marchandises sous un régime contractuel identifié (§13.4)."""
    __tablename__ = "merchant_allocations"
    id: Mapped[str] = pk("mal_")
    number: Mapped[str] = mapped_column(String(24), unique=True)
    merchant_id: Mapped[str] = fk("merchants.id", nullable=False)
    contract_id: Mapped[str] = fk("merchant_contracts.id", nullable=False)
    request_id: Mapped[str | None] = fk("merchant_allocation_requests.id")
    regime: Mapped[str] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(12), default="in_transit")  # in_transit | accepted | cancelled
    value: Mapped[Decimal] = mapped_column(MONEY)  # valeur au tarif commerçant
    cost_value: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)
    created_by_id: Mapped[str | None] = fk("users.id")
    accepted_at = mapped_column(DateTime, nullable=True)
    created_at = created()
    merchant = relationship("Merchant")
    lines = relationship("AllocationLine", back_populates="allocation", cascade="all, delete-orphan")


class AllocationLine(Base):
    __tablename__ = "merchant_allocation_lines"
    id: Mapped[str] = pk("mall_")
    allocation_id: Mapped[str] = fk("merchant_allocations.id", nullable=False)
    product_id: Mapped[str] = fk("products.id", nullable=False)
    quantity: Mapped[Decimal] = mapped_column(QTY)  # unité de stock
    unit_price: Mapped[Decimal] = mapped_column(MONEY)  # par unité de stock
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=ZERO)
    allocation = relationship("Allocation", back_populates="lines")
    product = relationship("Product")


class MerchantDeclaration(Base):
    """Vente, consommation, perte ou retour déclarés par un commerçant (§12.3, §12.4)."""
    __tablename__ = "merchant_declarations"
    id: Mapped[str] = pk("mdc_")
    merchant_id: Mapped[str] = fk("merchants.id", nullable=False)
    kind: Mapped[str] = mapped_column(String(12))  # sale | consumption | loss | return
    product_id: Mapped[str] = fk("products.id", nullable=False)
    quantity: Mapped[Decimal] = mapped_column(QTY)
    unit_price: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)  # prix appliqué au client final
    amount_due: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)  # dette créée envers Y-Thioune
    note: Mapped[str] = mapped_column(String(255), default="")
    idempotency_key: Mapped[str | None] = mapped_column(String(80), unique=True, nullable=True)
    created_by_id: Mapped[str | None] = fk("users.id")
    created_at = created()
    product = relationship("Product")


class MerchantDebt(Base):
    """Obligation financière : acteur, origine, échéance (§1.2 règle 5)."""
    __tablename__ = "merchant_debts"
    id: Mapped[str] = pk("mdb_")
    merchant_id: Mapped[str] = fk("merchants.id", nullable=False)
    origin_type: Mapped[str] = mapped_column(String(16))  # allocation | declaration | inventory
    origin_id: Mapped[str] = mapped_column(String(32))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    paid_amount: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)
    due_at = mapped_column(DateTime, nullable=False)
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | late | paid
    paid_at = mapped_column(DateTime, nullable=True)
    on_time: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    created_at = created()

    @property
    def remaining(self):
        return (self.amount or ZERO) - (self.paid_amount or ZERO)


class LimitHistory(Base):
    """Historique des plafonds (commerçants et crédit client)."""
    __tablename__ = "limit_history"
    id: Mapped[str] = pk("lh_")
    subject_type: Mapped[str] = mapped_column(String(10))  # merchant | credit
    subject_id: Mapped[str] = mapped_column(String(32), index=True)
    old_limit: Mapped[Decimal] = mapped_column(MONEY)
    new_limit: Mapped[Decimal] = mapped_column(MONEY)
    reason: Mapped[str] = mapped_column(String(255))
    actor_id: Mapped[str | None] = fk("users.id")
    created_at = created()


class LimitIncreaseRequest(Base):
    __tablename__ = "limit_increase_requests"
    id: Mapped[str] = pk("lir_")
    subject_type: Mapped[str] = mapped_column(String(10))  # merchant | credit
    subject_id: Mapped[str] = mapped_column(String(32), index=True)
    requested_by_id: Mapped[str | None] = fk("users.id")
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending | approved | rejected
    reviewed_by_id: Mapped[str | None] = fk("users.id")
    reviewed_at = mapped_column(DateTime, nullable=True)
    note: Mapped[str] = mapped_column(String(255), default="")
    created_at = created()


# =========================================================================== crédit client
class CreditAccount(Base):
    __tablename__ = "credit_accounts"
    id: Mapped[str] = pk("cra_")
    user_id: Mapped[str] = fk("users.id", nullable=False)
    limit: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("5000"))
    status: Mapped[str] = mapped_column(String(10), default="ok")  # ok | late (rouge) | blocked
    on_time_streak: Mapped[int] = mapped_column(Integer, default=0)
    delinquency_periods: Mapped[int] = mapped_column(Integer, default=0)  # périodes de 15 j déjà sanctionnées
    blocked_at = mapped_column(DateTime, nullable=True)
    created_at = created()
    user = relationship("User")
    __table_args__ = (UniqueConstraint("user_id"),)


class Loan(Base):
    __tablename__ = "credit_loans"
    id: Mapped[str] = pk("ln_")
    number: Mapped[str] = mapped_column(String(24), unique=True)
    account_id: Mapped[str] = fk("credit_accounts.id", nullable=False)
    order_id: Mapped[str | None] = fk("orders.id")
    amount: Mapped[Decimal] = mapped_column(MONEY)
    duration_days: Mapped[int] = mapped_column(Integer)
    granted_at = mapped_column(DateTime, nullable=False)
    due_at = mapped_column(DateTime, nullable=False)
    terms: Mapped[str] = mapped_column(Text, default="")
    repaid_amount: Mapped[Decimal] = mapped_column(MONEY, default=ZERO)
    status: Mapped[str] = mapped_column(String(10), default="active")  # active | late | repaid
    repaid_at = mapped_column(DateTime, nullable=True)
    on_time: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    granted_by_id: Mapped[str | None] = fk("users.id")
    created_at = created()
    account = relationship("CreditAccount")

    @property
    def remaining(self):
        return (self.amount or ZERO) - (self.repaid_amount or ZERO)


class LoanRepayment(Base):
    __tablename__ = "credit_repayments"
    id: Mapped[str] = pk("lr_")
    loan_id: Mapped[str] = fk("credit_loans.id", nullable=False)
    payment_id: Mapped[str] = fk("payments.id", nullable=False)
    amount: Mapped[Decimal] = mapped_column(MONEY)
    created_at = created()


# =========================================================================== allocation GPU (readme_cons §5.1)
# Tables historiques de l'ancienne allocation GPU : la gestion des GPU relève désormais entièrement de Y-GPU
# (ordinateurs internes, application desktop). Conservées vides pour ne rien perdre ; plus aucun code ne les écrit.
class WalletEntry(Base):
    """Compte de rémunération GPU, distinct de la comptabilité métier. Référence unique = idempotence."""
    __tablename__ = "gpu_wallet_entries"
    id: Mapped[str] = pk("we_")
    user_id: Mapped[str] = fk("users.id", nullable=False)
    kind: Mapped[str] = mapped_column(String(24))  # contribution | payment_deduction | withdrawal | withdrawal_reversal
    amount: Mapped[Decimal] = mapped_column(MONEY)  # positif = crédit, négatif = débit
    reference: Mapped[str] = mapped_column(String(80), unique=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at = created()


class Withdrawal(Base):
    __tablename__ = "gpu_withdrawals"
    id: Mapped[str] = pk("wd_")
    user_id: Mapped[str] = fk("users.id", nullable=False)
    amount: Mapped[Decimal] = mapped_column(MONEY)
    method: Mapped[str] = mapped_column(String(16))  # wave | orange_money
    phone: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(14), default="requested")  # requested|transferring|completed|failed
    note: Mapped[str] = mapped_column(String(255), default="")
    receipt_number: Mapped[str] = mapped_column(String(30), default="")
    processed_by_id: Mapped[str | None] = fk("users.id")
    created_at = created()
    processed_at = mapped_column(DateTime, nullable=True)
    user = relationship("User", foreign_keys=[user_id])


class GpuAllocation(Base):
    """Ressource GPU qu'un utilisateur met à disposition de Workshop Cloud depuis sa machine."""
    __tablename__ = "gpu_allocations"
    id: Mapped[str] = pk("gpa_")
    user_id: Mapped[str] = fk("users.id", nullable=False)
    device_name: Mapped[str] = mapped_column(String(80))
    gpu_model: Mapped[str] = mapped_column(String(80), default="")
    vram_gb: Mapped[int] = mapped_column(Integer, default=0)
    hours_per_day: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(10), default="active")  # active | paused | revoked
    created_at = created()


# =========================================================================== gestion locale (readme_cons §5.1, §9)
class LocalDevice(Base):
    """Appareil de gestion locale (application desktop/mobile hors ligne) d'un point ou commerçant."""
    __tablename__ = "local_devices"
    id: Mapped[str] = pk("dev_")
    user_id: Mapped[str] = fk("users.id", nullable=False)
    name: Mapped[str] = mapped_column(String(80))
    location_id: Mapped[str] = fk("stock_locations.id", nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(10), default="active")  # active | revoked
    last_sync_at = mapped_column(DateTime, nullable=True)
    created_at = created()
    location = relationship("StockLocation")
    user = relationship("User")


class SyncBatch(Base):
    """Lot d'opérations envoyées par un appareil local ; rejoué sans doublon (clé unique)."""
    __tablename__ = "local_sync_batches"
    id: Mapped[str] = pk("syn_")
    device_id: Mapped[str] = fk("local_devices.id", nullable=False)
    batch_key: Mapped[str] = mapped_column(String(80), unique=True)
    received: Mapped[int] = mapped_column(Integer, default=0)
    applied: Mapped[int] = mapped_column(Integer, default=0)
    rejected: Mapped[list] = mapped_column(JSON, default=list)
    created_at = created()


# =========================================================================== transverse
class Counter(Base):
    """Numérotation unique des documents (CMD-2026-000001…)."""
    __tablename__ = "document_counters"
    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[int] = mapped_column(Integer, default=0)


class Document(Base):
    """Métadonnées des fichiers ; le contenu est dans SeaweedFS ou le stockage local (§17.2)."""
    __tablename__ = "documents"
    id: Mapped[str] = pk("doc_")
    key: Mapped[str] = mapped_column(String(255), unique=True)
    kind: Mapped[str] = mapped_column(String(24))
    owner_type: Mapped[str] = mapped_column(String(24))
    owner_id: Mapped[str] = mapped_column(String(32), index=True)
    filename: Mapped[str] = mapped_column(String(160), default="")
    sha256: Mapped[str] = mapped_column(String(64), default="")
    uploaded_by_id: Mapped[str | None] = fk("users.id")
    created_at = created()


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[str] = pk("ntf_")
    user_id: Mapped[str] = fk("users.id", nullable=False)
    category: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str] = mapped_column(String(255), default="")
    dedup_key: Mapped[str | None] = mapped_column(String(120), unique=True, nullable=True)
    read_at = mapped_column(DateTime, nullable=True)
    created_at = created()


class AuditLog(Base):
    """Journal d'audit (§21.3) — jamais de secret ni de mot de passe."""
    __tablename__ = "audit_logs"
    id: Mapped[str] = pk("aud_")
    actor_id: Mapped[str | None] = fk("users.id")
    action: Mapped[str] = mapped_column(String(60), index=True)
    resource_type: Mapped[str] = mapped_column(String(30))
    resource_id: Mapped[str] = mapped_column(String(32), default="", index=True)
    before: Mapped[dict] = mapped_column(JSON, default=dict)
    after: Mapped[dict] = mapped_column(JSON, default=dict)
    reason: Mapped[str] = mapped_column(String(255), default="")
    correlation_id: Mapped[str] = mapped_column(String(40), default="")
    origin: Mapped[str] = mapped_column(String(80), default="")
    created_at = created()
    actor = relationship("User")


class OutboxEvent(Base):
    """Transactional outbox (§22.2) : écrit dans la même transaction que l'opération métier."""
    __tablename__ = "outbox_events"
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)  # ordre de publication
    id: Mapped[str] = mapped_column(String(36), unique=True)  # identifiant unique de l'événement
    event_type: Mapped[str] = mapped_column(String(60), index=True)
    source: Mapped[str] = mapped_column(String(24), default="operations")
    entity_id: Mapped[str] = mapped_column(String(32), default="")
    correlation_id: Mapped[str] = mapped_column(String(40), default="")
    schema_version: Mapped[int] = mapped_column(Integer, default=1)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    occurred_at = created()
    published_at = mapped_column(DateTime, nullable=True, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(String(255), default="")


class JobRun(Base):
    __tablename__ = "job_runs"
    id: Mapped[str] = pk("job_")
    job: Mapped[str] = mapped_column(String(60))
    key: Mapped[str] = mapped_column(String(80), unique=True)
    status: Mapped[str] = mapped_column(String(10), default="running")
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    started_at = created()
    finished_at = mapped_column(DateTime, nullable=True)


Index("ix_affiliation_customer_active", Affiliation.customer_id, Affiliation.active)
Index("ix_movements_product_created", StockMovement.product_id, StockMovement.created_at)


class AssistantMessage(Base):
    """Échanges avec l'assistant Y-Thioune (modèle de conversation propre au projet, servi par Y-GPU)."""
    __tablename__ = "assistant_messages"
    id: Mapped[str] = pk("asm_")
    user_id: Mapped[str] = fk("users.id", nullable=False)
    role: Mapped[str] = mapped_column(String(10))  # user | assistant
    content: Mapped[str] = mapped_column(Text)
    engine: Mapped[str] = mapped_column(String(12), default="")  # ygpu | local
    created_at = created()
