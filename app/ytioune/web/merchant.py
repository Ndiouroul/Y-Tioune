"""Espace commerçant (revendeur direct / transformateur) — /commerce (§12.3, §12.4, §13)."""
from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from ..db import Session
from ..models import Allocation
from ..services import access, catalog, local, merchants
from ..utils import Forbidden, NotFound
from .helpers import form_items, operational_required

bp = Blueprint("merchant", __name__, url_prefix="/commerce")


def _me():
    m = access.merchant_for(g.user)
    if not m:
        raise Forbidden("Cet espace est réservé aux commerçants partenaires.")
    return m


@bp.route("/", methods=["GET", "POST"])
@operational_required
def home():
    m = _me()
    if request.method == "POST":
        action, f = request.form.get("action"), request.form
        if action == "declare":
            merchants.declare(g.user, m, f.get("kind"), f.get("product_id"), f.get("quantity"), f.get("unit_price"),
                              f.get("note", ""), idempotency_key=f.get("idempotency_key"))
            flash("Déclaration enregistrée.", "success")
        elif action == "request":
            merchants.request_allocation(g.user, m, form_items(), f.get("note", ""))
            flash("Demande transmise à votre point de contact et au responsable de quartier.", "success")
        elif action == "increase":
            merchants.request_increase(g.user, m)
            flash("Demande d'augmentation transmise.", "success")
        return redirect(url_for("merchant.home"))
    return render_template("merchant/home.html", m=m, s=merchants.summary(m), debts=merchants.debts(m),
                           allocations=merchants.allocations(m), declarations=merchants.declarations(m, 50),
                           dkinds=merchants.DECLARATION_KINDS, regimes=merchants.REGIMES, kinds=merchants.KINDS,
                           products=catalog.search(only_available=True, limit=1000),
                           max_limit=merchants.MAX_LIMIT[m.kind])


@bp.route("/mises-a-disposition/<allocation_id>", methods=["GET", "POST"])
@operational_required
def allocation(allocation_id):
    m = _me()
    alloc = Session.get(Allocation, allocation_id)
    if not alloc or alloc.merchant_id != m.id:
        raise NotFound("Mise à disposition introuvable.")
    if request.method == "POST":
        merchants.accept_allocation(g.user, alloc)
        flash("Réception confirmée.", "success")
        return redirect(url_for("merchant.home"))
    return render_template("merchant/allocation.html", m=m, alloc=alloc, regimes=merchants.REGIMES)


@bp.route("/appareils", methods=["GET", "POST"])
@operational_required
def devices():
    m = _me()
    token = None
    if request.method == "POST":
        if request.form.get("action") == "revoke":
            local.revoke_device(g.user, request.form.get("device_id"))
        else:
            _, token = local.register_device(g.user, request.form.get("name"), merchants.location(m).id)
    return render_template("staff/devices.html", devices=local.devices(g.user), locations=[merchants.location(m)],
                           token=token, merchant_space=True)

