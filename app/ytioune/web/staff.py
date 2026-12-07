"""Espace de gestion (direction, gérants, responsables, agents) — /gestion.

Chaque route vérifie le rôle ; chaque service revérifie le périmètre territorial (§21.1).
"""
import mimetypes

from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy import func, select

from ..db import Session
from ..models import (AllocationRequest, AuditLog, CashAdvance, CashSession, ConversionRule, Department, InventoryCount,
                      LimitIncreaseRequest, Order, Packaging, Payment, Point, RoleAssignment, StockLocation, Transfer,
                      User)
from ..services import (access, accounting_client, cash, catalog, credit, files, identity, inventory, local, merchants,
                        orders, organization, payments, procurement, sales, secretaries, storage)
from ..services import distribution
from ..utils import DomainError, NotFound, utcnow
from .helpers import base_url, form_items, roles_required, staff_required

bp = Blueprint("staff", __name__, url_prefix="/gestion")
MANAGERS = access.MANAGERS
POINT_ROLES = ("owner", "department_manager", "commune_manager", "quartier_manager", "point_manager")
SUPPLY = access.SUPPLY_ROLES
FINANCE = ("owner", "accountant", "department_manager", "commune_manager", "quartier_manager")


def _proof(field="proof"):
    return storage.save_upload(request.files.get(field), f"private/{field}", allowed=storage.DOC_EXT) or ""


def _get(model, obj_id, label="Élément"):
    obj = Session.get(model, obj_id or "")
    if not obj:
        raise NotFound(f"{label} introuvable.")
    return obj


# ------------------------------------------------------------------ tableau de bord
@bp.route("/")
@staff_required
def home():
    u = g.user
    point_ids = access.point_ids_in_scope(u)

    def scoped(q, col):
        if point_ids is None:
            return q
        return q.where(col.in_(point_ids or {""}))

    counts = {
        "orders": Session.scalar(scoped(select(func.count()).select_from(Order).where(
            Order.status.in_(("submitted", "pending_review", "approved", "preparing", "ready_for_dispatch",
                              "in_transit", "awaiting_payment", "ready_for_pickup"))), Order.point_id)) or 0,
        "payments": Session.scalar(scoped(select(func.count()).select_from(Payment).where(
            Payment.status == "under_review"), Payment.point_id)) or 0,
        "cash": Session.scalar(scoped(select(func.count()).select_from(CashSession).where(
            CashSession.status.in_(("submitted", "discrepancy"))), CashSession.point_id)) or 0,
        "roles": len(_pending_roles(u)),
        "requests": len(merchants.pending_requests(u)),
        "credit": len(credit.pending_increases(u)) if access.has_role(u, *MANAGERS) else 0,
    }
    return render_template("staff/home.html", counts=counts, points=access.managed_points(u),
                           roles=[(r, access.scope_label(r.scope_type, r.scope_id)) for r in access.active_roles(u)])


def _pending_roles(user):
    items = Session.scalars(select(RoleAssignment).where(RoleAssignment.status == "pending_validation")).all()
    return [r for r in items if access.scope_covers(user, r.scope_type, r.scope_id, ("quartier_manager", "owner"))]


# ------------------------------------------------------------------ organisation (§2)
@bp.route("/organisation", methods=["GET", "POST"])
@roles_required(*MANAGERS)
def organization_page():
    if request.method == "POST":
        kind, f = request.form.get("kind"), request.form
        if kind == "department":
            organization.create_department(g.user, f.get("name"), f.get("manager_email"), base_url())
        elif kind == "commune":
            organization.create_commune(g.user, f.get("parent_id"), f.get("name"))
        elif kind == "quartier":
            organization.create_quartier(g.user, f.get("parent_id"), f.get("name"))
        elif kind == "point":
            organization.create_point(g.user, f.get("parent_id"), f, request.files.get("photo"))
        flash("Créé.", "success")
        return redirect(url_for("staff.organization_page"))
    return render_template("staff/organization.html", departments=organization.tree(g.user), scopes=_scopes(g.user),
                           official=organization.available_departments())


@bp.route("/points/<point_id>", methods=["GET", "POST"])
@roles_required(*POINT_ROLES)
def point_detail(point_id):
    point = _get(Point, point_id, "Point")
    access.require_point(g.user, point.id)
    if request.method == "POST":
        organization.update_point(g.user, point, request.form)
        flash("Point mis à jour.", "success")
        return redirect(url_for("staff.point_detail", point_id=point.id))
    loc = organization.location_for_point(point.id)
    return render_template("staff/point.html", point=point, loc=loc, balances=inventory.balances(loc.id, True),
                           managers=organization.point_managers(point.id),
                           can_edit=access.can_manage_point(g.user, point.id, MANAGERS))


# ------------------------------------------------------------------ acteurs (Bot Main, §3)
def _creatable(user):
    if getattr(user, "is_system", False):
        return ["owner"]  # le compte système ne sert qu'à créer le compte propriétaire
    allowed = set()
    for name in access.role_names(user):
        allowed |= set(access.CAN_CREATE.get(name, ()))
    if access.is_secretary(user):
        allowed.discard("owner")
    return [r for r in access.ROLES if r in allowed]


def _scopes(user):
    """Périmètres proposés dans les formulaires (limités au périmètre de l'utilisateur)."""
    deps = organization.tree(user)
    out = {"department": [], "commune": [], "quartier": [], "point": []}
    for d in deps:
        if access.scope_covers(user, "department", d.id):
            out["department"].append((d.id, d.name))
        for c in d.communes:
            if access.scope_covers(user, "commune", c.id):
                out["commune"].append((c.id, f"{c.name} ({d.name})"))
            for q in c.quartiers:
                if access.scope_covers(user, "quartier", q.id):
                    out["quartier"].append((q.id, f"{q.name} — {c.name}"))
                for p in q.points:
                    if access.scope_covers(user, "point", p.id):
                        out["point"].append((p.id, f"{p.name} — {q.name}"))
    return out


# Groupes d'acteurs (menus « Agents » et « Responsables ») : rôles affichés et proposés à la création.
ACTOR_GROUPS = {
    "agents": ("Agents de terrain", ("field_agent",)),
    "responsables": ("Responsables", ("owner", "accountant", "department_manager", "commune_manager",
                                      "quartier_manager", "point_manager")),
}


@bp.route("/agents", methods=["GET", "POST"], endpoint="agents")
@roles_required("owner", "department_manager", "commune_manager", "quartier_manager")
def agents():
    return actors(group="agents")


@bp.route("/responsables", methods=["GET", "POST"], endpoint="managers")
@roles_required("owner", "department_manager", "commune_manager", "quartier_manager")
def managers():
    return actors(group="responsables")


@bp.route("/acteurs", methods=["GET", "POST"])
@roles_required("owner", "department_manager", "commune_manager", "quartier_manager", "field_agent")
def actors(group=None):
    group_label, group_roles = ACTOR_GROUPS.get(group, (None, None))
    if request.method == "POST":
        action = request.form.get("action")
        if action == "customer":
            user = identity.create_customer(g.user, request.form.get("email"), request.form.get("point_id"), base_url(),
                                            "direct")
            flash(f"Compte client créé : un lien d'activation a été envoyé à {user.email}.", "success")
        elif action == "staff":
            expires = None
            if request.form.get("expires_on"):
                from datetime import datetime
                try:
                    expires = datetime.strptime(request.form["expires_on"], "%Y-%m-%d")
                except ValueError:
                    raise DomainError("Date d'expiration invalide.")
            user, ra = identity.create_staff(g.user, request.form.get("email"), request.form.get("role"),
                                             request.form.get("scope_id"), base_url(), expires)
            flash(f"{access.ROLES[ra.role]} : {user.email} " +
                  ("(en attente de validation du responsable de quartier)." if ra.status != "active" else "créé."),
                  "success")
        elif action in ("validate", "reject"):
            identity.validate_role(g.user, _get(RoleAssignment, request.form.get("assignment_id"), "Rôle"),
                                   action == "validate")
            flash("Décision enregistrée.", "success")
        return redirect(url_for({"agents": "staff.agents", "responsables": "staff.managers"}.get(group, "staff.actors")))
    q = (request.args.get("q") or "").strip().lower()
    users = []
    if access.has_role(g.user, *MANAGERS):
        query = select(User).order_by(User.created_at.desc()).limit(300)
        if q:
            query = query.where(func.lower(User.email).like(f"%{q}%") | func.lower(User.last_name).like(f"%{q}%"))
        users = [u for u in Session.scalars(query) if u.id == g.user.id or identity.can_manage_user(g.user, u)
                 or (identity.current_affiliation(u) and access.can_manage_point(
                     g.user, identity.current_affiliation(u).point_id, MANAGERS))]
    else:
        users = Session.scalars(select(User).where(User.created_by_id == g.user.id)
                                .order_by(User.created_at.desc()).limit(300)).all()
    creatable = _creatable(g.user)
    if group_roles:
        users = [u for u in users if any(r.role in group_roles and r.status != "revoked" for r in u.roles)]
        creatable = [r for r in creatable if r in group_roles]
    return render_template("staff/actors.html", users=users, creatable=creatable, scopes=_scopes(g.user),
                           pending=_pending_roles(g.user), states=identity.STATES, q=q, group=group,
                           group_label=group_label,
                           can_create_customer=not group and not g.user.is_system
                           and access.has_role(g.user, "field_agent", "quartier_manager", "owner"))


@bp.route("/secretaires", methods=["GET", "POST"])
@roles_required(*secretaries.BOSS_ROLES)
def secretaries_page():
    """Comptes secrétaires du responsable (le propriétaire voit tous les comptes secrétaires)."""
    if request.method == "POST":
        action = request.form.get("action")
        if action == "create":
            user, _ = secretaries.create(g.user, request.form.get("email"), request.form.get("source"), base_url())
            flash(f"Compte secrétaire créé : un lien d'activation a été envoyé à {user.email}."
                  if user.state == "pending_activation" else f"{user.email} est désormais votre secrétaire.", "success")
        elif action == "revoke":
            secretaries.revoke(g.user, request.form.get("assignment_id"), request.form.get("reason", ""))
            flash("Accès de secrétaire retiré.", "success")
        return redirect(url_for("staff.secretaries_page"))
    return render_template("staff/secretaries.html", rows=secretaries.listing(g.user),
                           sources=secretaries.sources(g.user), states=identity.STATES)


@bp.route("/acteurs/<user_id>", methods=["GET", "POST"])
@roles_required(*MANAGERS, "field_agent")
def actor_detail(user_id):
    target = _get(User, user_id, "Compte")
    aff = identity.current_affiliation(target)
    visible = target.created_by_id == g.user.id or identity.can_manage_user(g.user, target) or (
        aff and access.can_manage_point(g.user, aff.point_id, MANAGERS))
    access.require(visible, "Compte hors de votre périmètre.")
    if request.method == "POST":
        action = request.form.get("action")
        if action in ("active", "disabled", "suspended"):
            identity.change_account_state(g.user, target, action, request.form.get("reason"))
        elif action == "resend":
            identity.resend_activation(g.user, target, base_url())
            flash("Lien d'activation renvoyé.", "success")
        elif action == "revoke_role":
            identity.revoke_role(g.user, _get(RoleAssignment, request.form.get("assignment_id"), "Rôle"),
                                 request.form.get("reason", ""))
        elif action == "affiliate":
            identity.affiliate(target, _get(Point, request.form.get("point_id"), "Point"), g.user,
                               request.form.get("reason", ""))
        return redirect(url_for("staff.actor_detail", user_id=target.id))
    # Confidentialité (§3.2) : l'agent créateur ne voit ni pseudonyme ni téléphone.
    full = identity.can_manage_user(g.user, target) or (aff and access.can_manage_point(g.user, aff.point_id, MANAGERS))
    return render_template("staff/actor.html", target=target, full=full, states=identity.STATES,
                           affiliations=identity.affiliations(target), scopes=_scopes(g.user),
                           label=access.scope_label, can_manage=identity.can_manage_user(g.user, target))


# ------------------------------------------------------------------ produits génériques
@bp.route("/produits", methods=["GET", "POST"])
@staff_required
def products_page():
    """Produits génériques (nom + unité) : utilisés sur les factures d'achat ; réels dès leur première entrée en stock."""
    if request.method == "POST":
        if request.form.get("action") == "family":
            catalog.create_family(g.user, request.form.get("name"), request.form.get("category"))
            flash("Famille créée.", "success")
        elif request.form.get("action") == "update":
            p = catalog.get(request.form.get("product_id"))
            catalog.update_product(g.user, p, request.form, request.files.get("image"))
            flash(f"Produit mis à jour : {p.name}.", "success")
        else:
            p = catalog.create_generic(g.user, request.form, request.files.get("image"))
            flash(f"Produit générique créé : {p.name} ({p.stock_unit}).", "success")
        return redirect(url_for("staff.products_page"))
    q = request.args.get("q", "")
    return render_template("staff/products.html", generics=catalog.search(q, generic=True, limit=1000),
                           real=catalog.search(q, generic=False, limit=1000), families=catalog.families(),
                           units=catalog.units(), can_edit=catalog.can_edit(g.user),
                           can_modify=catalog.can_modify(g.user), q=q)


# ------------------------------------------------------------------ points de vente
@bp.route("/points-de-vente", methods=["GET", "POST"])
@roles_required(*MANAGERS)
def points_page():
    if request.method == "POST":
        point = organization.create_point(g.user, request.form.get("quartier_id"), request.form,
                                          request.files.get("photo"))
        flash(f"Point de vente créé : {point.name}.", "success")
        return redirect(url_for("staff.points_page"))
    scopes = _scopes(g.user)
    points = [(pt, q, c, d) for d in organization.tree(g.user) for c in d.communes for q in c.quartiers
              for pt in q.points if access.scope_covers(g.user, "point", pt.id)]
    return render_template("staff/points.html", points=points, quartiers=scopes["quartier"])


# ------------------------------------------------------------------ catalogue (§4, §5, §7)
@bp.route("/catalogue", methods=["GET", "POST"])
@staff_required
def catalog_page():
    if request.method == "POST":
        if request.form.get("action") == "family":
            catalog.create_family(g.user, request.form.get("name"), request.form.get("category"))
            flash("Famille créée.", "success")
            return redirect(url_for("staff.catalog_page"))
        p = catalog.create_product(g.user, request.form, request.files.get("image"))
        flash(f"Produit créé : {p.sku}.", "success")
        return redirect(url_for("staff.product_detail", product_id=p.id))
    return render_template("staff/catalog.html", products=catalog.search(request.args.get("q", "")),
                           families=catalog.families(), units=catalog.units(), can_edit=catalog.can_edit(g.user))


@bp.route("/catalogue/<product_id>", methods=["GET", "POST"])
@staff_required
def product_detail(product_id):
    p = catalog.get(product_id)
    if request.method == "POST":
        action = request.form.get("action")
        if action == "update":
            catalog.update_product(g.user, p, request.form, request.files.get("image"))
        elif action == "prices":
            changed = catalog.set_prices(g.user, p, {c: request.form.get(c) for c in catalog.PRICE_FIELDS},
                                         request.form.get("reason"))
            flash("Prix mis à jour." if changed else "Aucun changement.", "success")
        elif action == "packaging":
            catalog.add_packaging(g.user, p, request.form.get("name"), request.form.get("factor"))
        elif action == "conversion":
            catalog.add_conversion(g.user, p, catalog.get(request.form.get("to_product_id")),
                                   request.form.get("from_quantity"), request.form.get("to_quantity"),
                                   request.form.get("note"))
        return redirect(url_for("staff.product_detail", product_id=p.id))
    return render_template("staff/product.html", p=p, families=catalog.families(), history=catalog.price_history(p),
                           packagings=Session.scalars(select(Packaging).where(Packaging.product_id == p.id)).all(),
                           conversions=Session.scalars(select(ConversionRule).where(
                               ConversionRule.from_product_id == p.id)).all(),
                           products=catalog.search(limit=1000, generic=None), total=catalog.total_stock(p.id),
                           can_edit=catalog.can_modify(g.user), lots=inventory.lots_in_stock(p.id))


@bp.route("/catalogue/<product_id>/etiquette")
@staff_required
def product_label(product_id):
    return render_template("staff/label.html", p=catalog.get(product_id))


@bp.route("/scan")
@staff_required
def scan():
    code = request.args.get("code", "")
    p = catalog.find_by_code(code)
    if p:
        return redirect(url_for("staff.product_detail", product_id=p.id))
    if code:
        flash("Aucun produit ne correspond à ce code.", "error")
    return render_template("public/scanner.html", code=code, staff=True)


# ------------------------------------------------------------------ approvisionnement (§6, §16.3)
@bp.route("/achats", methods=["GET", "POST"])
@roles_required(*SUPPLY, "accountant")
def purchases():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "supplier":
            procurement.create_supplier(g.user, request.form)
            flash("Fournisseur ajouté.", "success")
        elif action == "new":
            inv = procurement.new_draft(g.user)
            return redirect(url_for("staff.purchase_detail", invoice_id=inv.id))
        elif action == "invoice":
            from ..accounting.ledger import parse_day
            inv = procurement.create_invoice(g.user, request.form.get("supplier_id"), request.form.get("location_id"),
                                             parse_day(request.form.get("invoice_date"), utcnow().date()),
                                             request.form.get("supplier_reference"), request.form.get("notes"))
            return redirect(url_for("staff.purchase_detail", invoice_id=inv.id))
        return redirect(url_for("staff.purchases"))
    return render_template("staff/purchases.html", invoices=procurement.invoices(g.user, request.args.get("statut")),
                           suppliers=procurement.suppliers(), locations=procurement.central_locations(g.user),
                           can_buy=_can_buy(), can_approve=procurement.can_approve(g.user),
                           departments_open=Session.scalar(select(func.count()).select_from(Department)),
                           to_approve=[i for i in procurement.invoices(g.user, "submitted")])


@bp.route("/achats/<invoice_id>", methods=["GET", "POST"])
@roles_required(*SUPPLY, "accountant")
def purchase_detail(invoice_id):
    inv = procurement.get_invoice(invoice_id, g.user)
    if request.method == "POST":
        action = request.form.get("action")
        if action == "supplier":
            sup = procurement.set_supplier(g.user, inv, request.form)
            flash(f"Fournisseur : {sup.name}.", "success")
        elif action == "details":
            procurement.set_details(g.user, inv, request.form)
            flash("Informations de la facture enregistrées.", "success")
        elif action == "document":
            procurement.attach_document(g.user, inv, _proof("document"))
            flash("Pièce jointe ajoutée.", "success")
        elif action == "line":
            procurement.add_line(g.user, inv, request.form)
            flash("Produit ajouté à la facture.", "success")
        elif action == "remove_line":
            procurement.remove_line(g.user, inv, request.form.get("line_id"))
        elif action == "expense":
            procurement.add_expense(g.user, inv, request.form.get("kind"), request.form.get("amount"),
                                    request.form.get("label"))
        elif action == "submit":
            doc = _proof("document")
            inv, created = procurement.submit_invoice(g.user, inv, [doc] if doc else None)
            if inv.status == "validated":
                flash("Facture enregistrée : stock du département chargé et comptabilité mise à jour.", "success")
            else:
                flash("Facture soumise au propriétaire : le stock sera chargé dès son autorisation." if created
                      else "Facture déjà soumise.", "success")
        elif action == "approve":
            _, created = procurement.validate_invoice(g.user, inv)
            flash("Achat autorisé : stock chargé et comptabilité mise à jour." if created
                  else "Achat déjà autorisé.", "success")
        elif action == "reject":
            procurement.reject_invoice(g.user, inv, request.form.get("reason", ""))
            flash("Achat refusé : la facture revient au gérant.", "success")
        elif action == "cancel":
            procurement.cancel_invoice(g.user, inv, request.form.get("reason", ""))
        elif action == "pay":
            procurement.pay_supplier(g.user, inv, request.form.get("amount"), request.form.get("source"),
                                     request.form.get("reference"), request.form.get("advance_id"))
            flash("Règlement enregistré.", "success")
        return redirect(url_for("staff.purchase_detail", invoice_id=inv.id))
    return render_template("staff/purchase.html", inv=inv, products=procurement.products_for_purchase(),
                           expense_kinds=procurement.EXPENSE_KINDS, sources=procurement.SOURCES,
                           advances=procurement.advances(g.user, "open"), suppliers=procurement.suppliers(),
                           locations=procurement.central_locations(g.user), units=catalog.units(),
                           purchase_units=procurement.PURCHASE_UNITS, can_buy=_can_buy(inv),
                           can_approve=procurement.can_approve(g.user))


def _can_buy(inv=None):
    try:
        procurement._require_buyer(g.user, inv.location.department_id if inv else None)
        return not g.user.is_system
    except Exception:
        return False


@bp.route("/avances", methods=["GET", "POST"])
@roles_required(*SUPPLY, "accountant")
def advances():
    if request.method == "POST":
        if request.form.get("action") in ("approve", "reject"):
            procurement.decide_advance(g.user, _get(CashAdvance, request.form.get("advance_id"), "Avance"),
                                       request.form.get("action") == "approve", request.form.get("note", ""))
            flash("Décision enregistrée.", "success")
        elif request.form.get("action") == "settle":
            procurement.settle_advance(g.user, _get(CashAdvance, request.form.get("advance_id"), "Avance"),
                                       request.form.get("returned"), request.form.get("return_to"))
            flash("Avance soldée.", "success")
        else:
            adv = procurement.issue_advance(g.user, request.form, _proof())
            flash("Avance enregistrée." if adv.status == "open" else
                  "Avance demandée : le propriétaire doit l'autoriser avant toute sortie d'argent.", "success")
        return redirect(url_for("staff.advances"))
    return render_template("staff/advances.html", advances=procurement.advances(g.user), sources=procurement.SOURCES,
                           departments=organization.tree(g.user), suppliers=procurement.suppliers(),
                           can_buy=_can_buy(), can_approve=procurement.can_approve(g.user))


# ------------------------------------------------------------------ chaîne verticale du stock
@bp.route("/repartition", methods=["GET", "POST"])
@roles_required("owner", "department_manager", "commune_manager", "quartier_manager", "point_manager", "accountant")
def distribution_page():
    """Département → communes → quartiers : envois dédiés, demandes de réassort, réceptions, traçabilité."""
    if request.method == "POST":
        action, f = request.form.get("action"), request.form
        if action == "send":
            src = distribution.get_level(f.get("source_id"), g.user)
            dest = distribution.get_level(f.get("destination_id"), g.user) if f.get("destination_id") else None
            if dest is None:
                raise DomainError("Choisissez le destinataire.")
            tr = distribution.send(g.user, src, dest, form_items(), f.get("note"), f.get("transport", ""),
                                   f.get("carrier", ""))
            flash(f"Envoi {tr.number} expédié vers {dest.name} : réception à confirmer par le destinataire.",
                  "success")
        elif action == "request":
            loc = distribution.get_level(f.get("location_id"), g.user)
            req = distribution.request_restock(g.user, loc, form_items(), f.get("note"))
            flash(f"Demande {req.number} envoyée au niveau supérieur.", "success")
        elif action == "fulfill":
            req = distribution.get_request(f.get("request_id"))
            quantities = {pid: f.get(f"q_{pid}") for pid in (i["product_id"] for i in req.items)
                          if f.get(f"q_{pid}") not in (None, "")}
            tr = distribution.fulfill(g.user, req, quantities, f.get("note", ""), f.get("transport", ""),
                                      f.get("carrier", ""))
            flash(f"Demande honorée : envoi {tr.number} expédié.", "success")
        elif action == "reject":
            distribution.reject(g.user, distribution.get_request(f.get("request_id")), f.get("note", ""))
            flash("Demande refusée.", "success")
        elif action == "receive":
            tr = distribution.get_transfer(f.get("transfer_id"))
            received = {l.id: f.get(f"r_{l.id}") for l in tr.lines if f.get(f"r_{l.id}") not in (None, "")}
            distribution.receive(g.user, tr, received, f.get("note", ""))
            flash(f"Réception de {tr.number} confirmée.", "success")
        return redirect(url_for("staff.distribution_page"))
    managed = distribution.managed_levels(g.user)
    visible = distribution.visible_levels(g.user)
    return render_template("staff/distribution.html", managed=managed, visible=visible,
                           children={l.id: organization.child_locations(l) for l in managed},
                           parents={l.id: organization.parent_location(l) for l in managed},
                           stock={l.id: distribution.stock_of(l) for l in visible},
                           products=procurement.products_for_purchase(),
                           incoming=distribution.incoming_transfers(managed),
                           to_serve=distribution.pending_requests(managed, as_supplier=True),
                           mine=distribution.pending_requests(managed, as_supplier=False),
                           trace=distribution.trace(visible), transports=distribution.TRANSPORTS,
                           levels=distribution.LEVELS, catalog_get=catalog.get)


# ------------------------------------------------------------------ stocks (§8)
@bp.route("/stocks")
@staff_required
def stocks():
    locs = inventory.locations_for(g.user)
    return render_template("staff/stocks.html", locations=locs, kinds=inventory.LOCATION_KINDS,
                           valuation=inventory.valuation() if access.is_global(g.user, "owner", "accountant") else None,
                           transfers=_transfers_for(locs))


def _transfers_for(locs):
    ids = {l.id for l in locs}
    items = Session.scalars(select(Transfer).order_by(Transfer.created_at.desc()).limit(200)).all()
    return [t for t in items if t.source_id in ids or t.destination_id in ids]


@bp.route("/stocks/<location_id>", methods=["GET", "POST"])
@staff_required
def location_detail(location_id):
    loc = inventory.get_location(location_id, g.user)
    if request.method == "POST":
        action = request.form.get("action")
        if action == "loss":
            inventory.declare_loss(g.user, loc, catalog.get(request.form.get("product_id")),
                                   request.form.get("quantity"), request.form.get("kind"), request.form.get("reason"))
            flash("Perte enregistrée.", "success")
        elif action == "condition":
            rule = _get(ConversionRule, request.form.get("rule_id"), "Règle")
            consumed, produced = inventory.condition(g.user, loc, rule, request.form.get("runs"), request.form.get("reason"))
            flash(f"Conditionnement : {consumed} consommés, {produced} produits.", "success")
        elif action == "ship":
            dest = _get(StockLocation, request.form.get("destination_id"), "Destination")
            tr = distribution.send(g.user, loc, dest, form_items(), request.form.get("note"),
                                   request.form.get("transport", ""), request.form.get("carrier", ""))
            flash(f"Transfert {tr.number} expédié.", "success")
        elif action == "count":
            count = inventory.open_count(g.user, loc, participants=request.form.get("participants"),
                                         note=request.form.get("note"))
            return redirect(url_for("staff.count_detail", count_id=count.id))
        return redirect(url_for("staff.location_detail", location_id=loc.id))
    return render_template("staff/location.html", loc=loc, balances=inventory.balances(loc.id),
                           movements=inventory.movements(loc.id, limit=100), kinds=inventory.KINDS,
                           destinations=[l for l in Session.scalars(select(StockLocation).where(
                               StockLocation.active.is_(True), StockLocation.kind.in_(("central", "point")))) if l.id != loc.id],
                           rules=inventory.conversion_rules(), products=catalog.search(limit=1000, generic=None),
                           counts=Session.scalars(select(InventoryCount).where(InventoryCount.location_id == loc.id)
                                                  .order_by(InventoryCount.created_at.desc()).limit(20)).all())


@bp.route("/transferts/<transfer_id>", methods=["GET", "POST"])
@staff_required
def transfer_detail(transfer_id):
    tr = _get(Transfer, transfer_id, "Transfert")
    locs = inventory.locations_for(g.user)
    access.require(tr.source in locs or tr.destination in locs, "Transfert hors de votre périmètre.")
    if request.method == "POST":
        received = {l.id: request.form.get(f"received_{l.id}") for l in tr.lines}
        if tr.order_id:
            order = Session.get(Order, tr.order_id)
            orders.confirm_reception(g.user, order, tr) if order.status == "in_transit" else inventory.receive(g.user, tr)
        else:
            inventory.receive(g.user, tr, received, request.form.get("note", ""))
        flash("Réception enregistrée.", "success")
        return redirect(url_for("staff.transfer_detail", transfer_id=tr.id))
    return render_template("staff/transfer.html", tr=tr)


@bp.route("/inventaires/<count_id>", methods=["GET", "POST"])
@staff_required
def count_detail(count_id):
    count = _get(InventoryCount, count_id, "Inventaire")
    inventory.get_location(count.location_id, g.user)
    if request.method == "POST":
        values = {l.id: request.form.get(f"counted_{l.id}") for l in count.lines}
        reasons = {l.id: request.form.get(f"reason_{l.id}") for l in count.lines}
        inventory.record_counts(g.user, count, values, reasons)
        if request.form.get("action") == "validate":
            Session.flush()
            value = inventory.validate_count(g.user, count)
            flash(f"Inventaire validé. Écart valorisé : {value} FCFA.", "success")
        else:
            flash("Comptage enregistré.", "success")
        return redirect(url_for("staff.count_detail", count_id=count.id))
    return render_template("staff/count.html", count=count)


# ------------------------------------------------------------------ commandes (§9, §20)
@bp.route("/commandes")
@roles_required(*POINT_ROLES)
def orders_list():
    return render_template("staff/orders.html", orders=orders.for_staff(g.user, request.args.get("statut", "open")),
                           statuses=orders.STATUSES, current=request.args.get("statut", "open"))


@bp.route("/commandes/<order_id>", methods=["GET", "POST"])
@roles_required(*POINT_ROLES)
def order_detail(order_id):
    order = orders.get(order_id, g.user)
    if request.method == "POST":
        action, f = request.form.get("action"), request.form
        if action in ("approve", "reject", "review"):
            orders.review(g.user, order, action, f.get("note", ""))
        elif action == "adjust":
            orders.adjust_line(g.user, order, f.get("line_id"), f.get("quantity"), f.get("note", ""))
        elif action == "prepare":
            orders.start_preparation(g.user, order)
        elif action == "ready":
            orders.ready_for_dispatch(g.user, order)
        elif action == "dispatch":
            orders.dispatch(g.user, order)
        elif action == "receive":
            orders.confirm_reception(g.user, order)
        elif action == "pay":
            payments.pay_order(g.user, order, f.get("method"), f.get("transaction_ref", ""), _proof(),
                               f.get("loan_days"))
            flash("Paiement enregistré.", "success")
        elif action == "hand_over":
            _, sale = orders.hand_over(g.user, order)
            flash(f"Remise enregistrée — vente {sale.number}.", "success")
        elif action == "cancel":
            orders.cancel(g.user, order, f.get("reason", ""))
        elif action == "refund":
            orders.refund(g.user, order, f.get("reason", ""))
        return redirect(url_for("staff.order_detail", order_id=order.id))
    return render_template("staff/order.html", order=order, statuses=orders.STATUSES,
                           payments=payments.for_order(order.id), methods=payments.METHODS,
                           transitions=orders.TRANSITIONS.get(order.status, ()))


# ------------------------------------------------------------------ point de vente (§12.2)
@bp.route("/vente/<point_id>", methods=["GET", "POST"])
@roles_required("owner", "quartier_manager", "point_manager")
def pos(point_id):
    point = _get(Point, point_id, "Point")
    access.require_point(g.user, point.id, ("owner", "quartier_manager", "point_manager"))
    if request.method == "POST":
        f = request.form
        customer = identity.user_by_login(f.get("customer")) if f.get("customer") else None
        if f.get("customer") and not customer:
            raise DomainError("Client introuvable (email ou pseudonyme).")
        sale, _ = sales.point_sale(g.user, point.id, form_items(), customer_id=getattr(customer, "id", None),
                                   customer_name=f.get("customer_name", ""), customer_phone=f.get("customer_phone", ""),
                                   discount=f.get("discount") or 0, idempotency_key=f.get("idempotency_key"))
        if f.get("method"):
            payments.pay_sale(g.user, sale, f.get("method"), f.get("amount") or None, f.get("transaction_ref", ""),
                              _proof())
        flash(f"Vente {sale.number} enregistrée.", "success")
        return redirect(url_for("staff.sale_detail", sale_id=sale.id))
    loc = organization.location_for_point(point.id)
    return render_template("staff/pos.html", point=point, balances=inventory.balances(loc.id, only_positive=True),
                           methods=payments.METHODS,
                           can_discount=access.has_role(g.user, *sales.DISCOUNT_ROLES))


@bp.route("/ventes")
@roles_required(*POINT_ROLES, "accountant")
def sales_list():
    return render_template("staff/sales.html", sales=sales.for_staff(g.user, request.args.get("point")),
                           points=access.managed_points(g.user))


@bp.route("/ventes/<sale_id>", methods=["GET", "POST"])
@roles_required(*POINT_ROLES, "accountant")
def sale_detail(sale_id):
    sale = sales.get(sale_id, g.user)
    if request.method == "POST":
        action, f = request.form.get("action"), request.form
        if action == "pay":
            payments.pay_sale(g.user, sale, f.get("method"), f.get("amount"), f.get("transaction_ref", ""), _proof())
            flash("Paiement enregistré.", "success")
        elif action == "email":
            sales.send_invoice_email(g.user, sale.invoice, f.get("email"))
            flash("Facture envoyée par email.", "success")
        elif action == "whatsapp":
            link = sales.whatsapp_link(g.user, sale.invoice, f.get("phone"))
            Session.commit()
            return redirect(link)
        elif action == "cancel":
            sales.cancel(g.user, sale, f.get("reason"))
            flash("Vente annulée.", "success")
        return redirect(url_for("staff.sale_detail", sale_id=sale.id))
    return render_template("staff/sale.html", sale=sale, payments=payments.for_sale(sale.id),
                           methods=payments.METHODS,
                           remaining=sale.total - payments.confirmed_total(sale_id=sale.id)
                           - payments.pending_total(sale_id=sale.id),
                           invoice_url=sales.invoice_url(sale.invoice) if sale.invoice else "",
                           can_cancel=sale.point_id and access.can_manage_point(g.user, sale.point_id,
                                                                                 sales.DISCOUNT_ROLES))


# ------------------------------------------------------------------ paiements (§10)
@bp.route("/paiements", methods=["GET", "POST"])
@roles_required(*POINT_ROLES, "accountant")
def payments_list():
    if request.method == "POST":
        pay = payments.get(request.form.get("payment_id"), g.user)
        payments.review(g.user, pay, request.form.get("action") == "approve", request.form.get("note", ""))
        flash("Vérification enregistrée.", "success")
        return redirect(url_for("staff.payments_list", statut=request.args.get("statut", "")))
    status = request.args.get("statut") or None
    return render_template("staff/payments.html", items=payments.for_staff(g.user, status), statuses=payments.STATUSES,
                           methods=payments.METHODS, current=status or "",
                           can_review=access.has_role(g.user, *payments.REVIEW_ROLES))


# ------------------------------------------------------------------ caisse (§11)
@bp.route("/caisse")
@roles_required(*POINT_ROLES, "accountant")
def cash_list():
    return render_template("staff/cash_list.html", sessions=cash.sessions(g.user, request.args.get("statut")),
                           points=access.managed_points(g.user, ("owner", "quartier_manager", "point_manager")),
                           today=cash.local_today())


@bp.route("/caisse/point/<point_id>", methods=["GET", "POST"])
@roles_required("owner", "quartier_manager", "point_manager")
def cash_day(point_id):
    access.require_point(g.user, point_id, ("owner", "quartier_manager", "point_manager"))
    from ..accounting.ledger import parse_day
    day = parse_day(request.values.get("jour"), cash.local_today())
    if request.method == "POST":
        cs = cash.submit(g.user, point_id, day, request.form)
        flash("Remise déclarée : le responsable de quartier doit confirmer la réception.", "success")
        return redirect(url_for("staff.cash_detail", session_id=cs.id))
    cs = cash.session_for(point_id, day)
    start, end = cash.day_bounds(day)
    return render_template("staff/cash_day.html", cs=cs, point=_get(Point, point_id, "Point"), day=day,
                           sales=sales.for_staff(g.user, point_id, since=start),
                           pays=[p for p in payments.for_staff(g.user, point_id=point_id, since=start)
                                 if p.created_at < end], methods=payments.METHODS)


@bp.route("/caisse/<session_id>", methods=["GET", "POST"])
@roles_required(*POINT_ROLES, "accountant")
def cash_detail(session_id):
    cs = cash.get(session_id, g.user)
    if request.method == "POST":
        if request.form.get("action") == "justify":
            cash.justify(g.user, cs.id, request.form.get("explanation"))
        else:
            cash.confirm_receipt(g.user, cs.id, request.form)
        flash("Enregistré.", "success")
        return redirect(url_for("staff.cash_detail", session_id=cs.id))
    return render_template("staff/cash_detail.html", cs=cs, methods=cash.REMIT_METHODS, labels=payments.METHODS)


@bp.route("/depenses", methods=["GET", "POST"])
@roles_required(*POINT_ROLES, "accountant")
def expenses():
    if request.method == "POST":
        cash.record_expense(g.user, request.form, _proof())
        flash("Dépense enregistrée.", "success")
        return redirect(url_for("staff.expenses"))
    return render_template("staff/expenses.html", items=cash.expenses(g.user), categories=cash.EXPENSE_CATEGORIES,
                           sources=cash.EXPENSE_SOURCES, points=access.managed_points(g.user),
                           departments=organization.tree(g.user), advances=procurement.advances(g.user, "open"))


# ------------------------------------------------------------------ commerçants (§13, §14)
@bp.route("/commercants", methods=["GET", "POST"])
@roles_required(*MANAGERS, "point_manager", "accountant")
def merchants_list():
    if request.method == "POST":
        m = merchants.recruit(g.user, request.form, base_url(), _proof("contract"), request.files.get("photo"))
        flash(f"Commerçant {m.business_name} enregistré.", "success")
        return redirect(url_for("staff.merchant_detail", merchant_id=m.id))
    scopes = _scopes(g.user)
    return render_template("staff/merchants.html", items=merchants.for_user(g.user), kinds=merchants.KINDS,
                           regimes=merchants.REGIMES, quartiers=scopes["quartier"], points=scopes["point"],
                           can_recruit=access.has_role(g.user, *merchants.RECRUITERS),
                           requests=merchants.pending_requests(g.user))


@bp.route("/commercants/<merchant_id>", methods=["GET", "POST"])
@roles_required(*MANAGERS, "point_manager", "accountant")
def merchant_detail(merchant_id):
    m = merchants.get(merchant_id, g.user)
    if request.method == "POST":
        action, f = request.form.get("action"), request.form
        if action == "contract":
            merchants.sign_contract(g.user, m, f, _proof("contract"))
        elif action == "allocate":
            merchants.allocate(g.user, m, form_items())
            flash("Marchandises expédiées.", "success")
        elif action in ("approve_request", "reject_request"):
            merchants.decide_request(g.user, _get(AllocationRequest, f.get("request_id"), "Demande"),
                                     action == "approve_request", note=f.get("note", ""))
        elif action == "request":
            merchants.request_allocation(g.user, m, form_items(), f.get("note", ""))
            flash("Demande transmise au responsable de quartier.", "success")
        elif action in ("approve_increase", "reject_increase"):
            merchants.decide_increase(g.user, _get(LimitIncreaseRequest, f.get("request_id"), "Demande"),
                                      action == "approve_increase", f.get("note", ""))
        elif action == "repayment":
            merchants.record_repayment(g.user, m, f.get("amount"), f.get("method"), f.get("transaction_ref", ""),
                                       _proof())
            flash("Règlement enregistré.", "success")
        elif action == "status":
            merchants.set_status(g.user, m, f.get("status"), f.get("reason", ""))
        elif action == "inventory":
            loc = merchants.location(m)
            access.require(merchants.can_manage(g.user, m), "Inventaire organisé par le responsable de quartier.")
            count = inventory.open_count(g.user, loc, participants=f.get("participants"), note=f.get("note"))
            return redirect(url_for("staff.count_detail", count_id=count.id))
        return redirect(url_for("staff.merchant_detail", merchant_id=m.id))
    increases = Session.scalars(select(LimitIncreaseRequest).where(LimitIncreaseRequest.subject_type == "merchant",
                                                                   LimitIncreaseRequest.subject_id == m.id,
                                                                   LimitIncreaseRequest.status == "pending")).all()
    reqs = Session.scalars(select(AllocationRequest).where(AllocationRequest.merchant_id == m.id)
                           .order_by(AllocationRequest.created_at.desc()).limit(30)).all()
    return render_template("staff/merchant.html", m=m, s=merchants.summary(m), debts=merchants.debts(m),
                           allocations=merchants.allocations(m), declarations=merchants.declarations(m),
                           increases=increases, requests=reqs, kinds=merchants.KINDS, regimes=merchants.REGIMES,
                           dkinds=merchants.DECLARATION_KINDS, products=catalog.search(only_available=True, limit=1000),
                           can_manage=merchants.can_manage(g.user, m), max_limit=merchants.MAX_LIMIT[m.kind])


# ------------------------------------------------------------------ crédit client (§15)
@bp.route("/credit", methods=["GET", "POST"])
@roles_required(*POINT_ROLES, "accountant")
def credit_page():
    if request.method == "POST":
        action, f = request.form.get("action"), request.form
        if action in ("approve", "reject"):
            credit.decide_increase(g.user, _get(LimitIncreaseRequest, f.get("request_id"), "Demande"),
                                   action == "approve", f.get("note", ""))
        elif action == "repay":
            customer = identity.user_by_login(f.get("customer"))
            if not customer:
                raise NotFound("Client introuvable.")
            credit.record_repayment(g.user, customer, f.get("amount"), f.get("method"), f.get("point_id"),
                                    f.get("transaction_ref", ""), _proof())
            flash("Remboursement enregistré.", "success")
        elif action == "grant":
            pay = credit.grant(g.user, f.get("ref"), f.get("amount") or None, f.get("days") or None)
            flash(f"Crédit accordé : {pay.amount} FCFA.", "success")
        return redirect(url_for("staff.credit_page"))
    return render_template("staff/credit.html", accounts=credit.accounts_in_scope(g.user),
                           pending=credit.pending_increases(g.user), statuses=credit.STATUSES,
                           outstanding=credit.outstanding, points=access.managed_points(g.user, POINT_ROLES),
                           candidates=credit.candidates(g.user), max_days=credit.MAX_DAYS)


# ------------------------------------------------------------------ comptabilité (service indépendant, §16)
def _acc_filters():
    keys = ("department_id", "commune_id", "quartier_id", "point_id", "merchant_id")
    return accounting_client.scope_filters(g.user, {k: request.args.get(k) for k in keys})


@bp.route("/comptabilite")
@staff_required
def accounting():
    access.require(accounting_client.can_view(g.user), "Accès réservé à la comptabilité et à la hiérarchie.")
    filters = _acc_filters()
    params = {"start": request.args.get("start"), "end": request.args.get("end"), **filters}
    data = accounting_client.call("dashboard", params, g.user)
    return render_template("staff/accounting.html", d=data, filters=filters, scopes=_scopes(g.user),
                           args=request.args, can_write=accounting_client.can_write(g.user))


@bp.route("/comptabilite/journal", methods=["GET", "POST"])
@staff_required
def journal():
    access.require(accounting_client.can_view(g.user), "Accès refusé.")
    if request.method == "POST":
        access.require(accounting_client.can_write(g.user), "Réservé à la direction et à la comptabilité.")
        f = request.form
        if f.get("action") == "reverse":
            accounting_client.call("reverse", {"seq": f.get("seq"), "reason": f.get("reason")}, g.user)
            flash("Contre-passation enregistrée.", "success")
        elif f.get("action") == "manual":
            lines = [{"account": a, "debit": d or 0, "credit": c or 0} for a, d, c in
                     zip(f.getlist("account"), f.getlist("debit"), f.getlist("credit")) if a]
            accounting_client.call("manual", {"label": f.get("label"), "lines": lines,
                                              "justification": f.get("justification")}, g.user)
            flash("Écriture enregistrée.", "success")
        return redirect(url_for("staff.journal"))
    data = accounting_client.call("journal", {"limit": 200, "before": request.args.get("avant"),
                                              "type": request.args.get("type"), **_acc_filters()}, g.user)
    chart = accounting_client.call("chart", {}, g.user)["chart"]
    return render_template("staff/journal.html", entries=data["entries"], chart=chart,
                           can_write=accounting_client.can_write(g.user))


@bp.route("/comptabilite/controles", methods=["GET", "POST"])
@staff_required
def controls():
    access.require(accounting_client.can_view(g.user), "Accès refusé.")
    if request.method == "POST":
        access.require(accounting_client.can_write(g.user), "Réservé à la direction et à la comptabilité.")
        f = request.form
        if f.get("action") == "integrity":
            problems = accounting_client.call("integrity", {}, g.user)["problems"]
            flash(f"Contrôle terminé : {len(problems)} problème(s).", "error" if problems else "success")
        elif f.get("action") == "resolve":
            accounting_client.call("resolve", {"id": f.get("id"), "status": f.get("status"),
                                               "resolution": f.get("resolution"),
                                               "correction_seq": f.get("correction_seq")}, g.user)
            flash("Anomalie traitée.", "success")
        return redirect(url_for("staff.controls"))
    return render_template("staff/controls.html",
                           anomalies=accounting_client.call("anomalies", {}, g.user)["anomalies"],
                           closures=accounting_client.call("closures", {}, g.user)["closures"],
                           status=accounting_client.call("status", {}, g.user),
                           stock_problems=inventory.rebuild_check() if accounting_client.can_write(g.user) else [],
                           can_write=accounting_client.can_write(g.user))


# ------------------------------------------------------------------ audit, appareils, GPU, fichiers
@bp.route("/sauvegardes", methods=["GET", "POST"])
@roles_required("owner")
def backups_page():
    """Sauvegardes chiffrées et tests de restauration (readme_cons §26)."""
    from ..services import platform
    if not g.user.is_system:  # administrateur système (dashwood) uniquement
        abort(404)
    if request.method == "POST":
        platform.request_action(g.user, request.form.get("action", ""), request.form.get("name", ""))
        flash("Demande transmise au worker de sauvegarde.", "success")
        return redirect(url_for("staff.backups_page"))
    try:
        acc = accounting_client.call("backups", {}, g.user)
    except Exception:
        acc = None
    return render_template("staff/backups.html", backups=platform.overview(), acc_backups=acc, can_run_backups=True)


@bp.route("/audit")
@roles_required("owner", "accountant")
def audit_log():
    q = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(300)
    if request.args.get("action"):
        q = q.where(AuditLog.action.like(f"{request.args['action'][:40]}%"))
    return render_template("staff/audit.html", items=Session.scalars(q).all())


@bp.route("/appareils", methods=["GET", "POST"])
@roles_required("owner", "quartier_manager", "point_manager")
def devices():
    token = None
    if request.method == "POST":
        if request.form.get("action") == "revoke":
            local.revoke_device(g.user, request.form.get("device_id"))
            flash("Appareil révoqué.", "success")
        else:
            _, token = local.register_device(g.user, request.form.get("name"), request.form.get("location_id"))
    points = access.managed_points(g.user, ("owner", "quartier_manager", "point_manager"))
    locs = [organization.location_for_point(p.id) for p in points]
    return render_template("staff/devices.html", devices=local.devices(g.user), locations=[l for l in locs if l],
                           token=token)


@bp.route("/fichier/<path:key>")
@staff_required
def private_file(key):
    """Justificatifs : uniquement pour le personnel habilité, jamais servis publiquement."""
    if not key.startswith("private/") or ".." in key:
        abort(404)
    access.require(files.can_read(g.user, key), "Accès refusé.")
    data = storage.get_bytes(key)
    if data is None:
        abort(404)
    mime = mimetypes.guess_type(key)[0] or "application/octet-stream"
    if mime not in ("application/pdf", "image/png", "image/jpeg", "image/gif", "image/webp"):
        abort(404)
    return Response(data, mimetype=mime, headers={"Content-Disposition": "inline", "Cache-Control": "no-store"})

