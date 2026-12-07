"""Espace client direct : profil, catalogue, panier, commandes, achats, crédit, GPU, notifications (§9, §12.1)."""
from flask import Blueprint, current_app, flash, g, redirect, render_template, request, url_for
from sqlalchemy import select

from ..db import Session
from ..models import Notification
from ..services import catalog, credit, identity, orders, payments, sales
from ..utils import utcnow
from .helpers import client_ip, login_required, operational_required, otp_limiter

bp = Blueprint("account", __name__, url_prefix="/compte")


@bp.route("/")
@operational_required
def home():
    total, items = orders.cart_total(g.user)
    return render_template("account/home.html", orders=orders.for_customer(g.user)[:5], cart_count=len(items),
                           affiliation=identity.current_affiliation(g.user),
                           credit_account=credit.account_for(g.user, create=False))


# ------------------------------------------------------------------ profil, téléphone, sécurité
@bp.route("/profil", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "profile":
            identity.complete_profile(g.user, request.form, request.files.get("photo"))
            flash("Profil enregistré.", "success")
        elif action == "send_code":
            otp_limiter.check(f"{g.user.id}:{client_ip()}")
            pv, _ = identity.start_phone_verification(g.user)
            flash({"whatsapp": "Un code de vérification vous a été envoyé sur WhatsApp.",
                   "sms": "Un code de vérification vous a été envoyé par SMS.",
                   "email": "WhatsApp et SMS indisponibles : le code vous a été envoyé par email."}
                  .get(pv.channel, "Un code de vérification a été généré."), "info")
        elif action == "verify":
            otp_limiter.check(f"verify:{g.user.id}")
            identity.confirm_phone(g.user, request.form.get("code"))
            flash("Téléphone vérifié.", "success")
        elif action == "regional":
            identity.set_regional(g.user, request.form.get("language"), request.form.get("timezone"),
                                  current_app.config.get("LANGUAGES"))
            flash("Préférences enregistrées.", "success")
        elif action == "password":
            identity.change_password(g.user, request.form.get("current"), request.form.get("password"),
                                     request.form.get("password2"))
            from .auth import login_session
            login_session(g.user)
            flash("Mot de passe modifié.", "success")
        return redirect(url_for("account.profile"))
    from ..socle import regional
    return render_template("account/profile.html", affiliations=identity.affiliations(g.user),
                           states=identity.STATES, timezones=identity.TIMEZONES,
                           languages={c: regional.LANGUAGE_NAMES.get(c, c) for c in
                                      regional.available(current_app.config.get("LANGUAGES"))})


@bp.route("/notifications", methods=["GET", "POST"])
@login_required
def notifications():
    if request.method == "POST":
        for n in Session.scalars(select(Notification).where(Notification.user_id == g.user.id,
                                                            Notification.read_at.is_(None))):
            n.read_at = utcnow()
        return redirect(url_for("account.notifications"))
    items = Session.scalars(select(Notification).where(Notification.user_id == g.user.id)
                            .order_by(Notification.created_at.desc()).limit(200)).all()
    return render_template("account/notifications.html", items=items)


# ------------------------------------------------------------------ catalogue, panier, commandes (§9.1)
@bp.route("/catalogue")
@operational_required
def catalog_page():
    products = catalog.search(request.args.get("q", ""), request.args.get("famille") or None, only_available=True)
    return render_template("account/catalog.html", products=products, families=catalog.families(),
                           price=lambda p: catalog.price_for_user(p, g.user))


@bp.route("/panier", methods=["GET", "POST"])
@operational_required
def cart():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "add":
            orders.add_to_cart(g.user, request.form.get("product_id"), request.form.get("quantity") or 1)
            flash("Produit ajouté au panier.", "success")
            ref = request.referrer or ""
            return redirect(ref if ref.startswith(request.host_url) else url_for("account.cart"))
        if action == "update":
            orders.set_cart(g.user, request.form.get("product_id"), request.form.get("quantity") or 0)
        elif action == "order":
            order = orders.place_order(g.user, request.form.get("note", ""), request.form.get("idempotency_key"))
            flash(f"Commande {order.number} transmise à votre point de distribution.", "success")
            return redirect(url_for("account.order_detail", order_id=order.id))
        return redirect(url_for("account.cart"))
    total, items = orders.cart_total(g.user)
    return render_template("account/cart.html", items=items, total=total, affiliation=identity.current_affiliation(g.user),
                           price=lambda p: catalog.price_for_user(p, g.user))


@bp.route("/commandes")
@operational_required
def orders_list():
    return render_template("account/orders.html", orders=orders.for_customer(g.user), statuses=orders.STATUSES)


@bp.route("/commandes/<order_id>", methods=["GET", "POST"])
@operational_required
def order_detail(order_id):
    order = orders.get(order_id, g.user)
    if order.customer_id != g.user.id:
        return redirect(url_for("staff.order_detail", order_id=order.id))
    if request.method == "POST":
        action = request.form.get("action")
        if action == "cancel":
            orders.cancel(g.user, order, request.form.get("reason") or "Annulée par le client")
            flash("Commande annulée.", "success")
        return redirect(url_for("account.order_detail", order_id=order.id))
    return render_template("account/order.html", order=order, statuses=orders.STATUSES,
                           payments=payments.for_order(order.id),
                           can_cancel=order.status in orders.CANCEL_BY_CUSTOMER)


@bp.route("/achats")
@operational_required
def purchases():
    return render_template("account/purchases.html", sales=sales.for_customer(g.user))


# ------------------------------------------------------------------ crédit (§15)
@bp.route("/credit", methods=["GET", "POST"])
@operational_required
def credit_page():
    acc = credit.account_for(g.user, create=False)
    if request.method == "POST" and request.form.get("action") == "increase":
        credit.request_increase(g.user)
        flash("Demande d'augmentation transmise.", "success")
        return redirect(url_for("account.credit_page"))
    return render_template("account/credit.html", acc=acc, loans=credit.loans(acc) if acc else [],
                           available=credit.available(acc) if acc else 0,
                           outstanding=credit.outstanding(acc) if acc else 0,
                           history=credit.limit_history(acc) if acc else [], statuses=credit.STATUSES,
                           maximum=credit.MAXIMUM)


# ------------------------------------------------------------------ assistant (Y-GPU, modèle propre à Y-Thioune)

@bp.route("/assistant", methods=["GET", "POST"])
@operational_required
def assistant_page():
    from ..services import assistant
    if request.method == "POST":
        assistant.ask(g.user, request.form.get("message"))
        return redirect(url_for("account.assistant_page") + "#fin")
    return render_template("account/assistant.html", messages=assistant.history(g.user))


@bp.route("/photo/<kind>/<obj_id>")
@login_required
def photo(kind, obj_id):
    """Photos privées (profil, commerce) : la personne concernée ou le personnel ; jamais publiques."""
    import mimetypes
    from flask import Response, abort
    from ..db import Session
    from ..models import Merchant, User
    from ..services import access, storage
    if kind == "user":
        obj = Session.get(User, obj_id)  # le compte système reste invisible aux autres (socle/sysaccount)
        allowed = obj is not None and (obj.id == g.user.id or access.is_staff(g.user))
    elif kind == "merchant":
        obj = Session.get(Merchant, obj_id)
        allowed = obj is not None and (obj.user_id == g.user.id or access.is_staff(g.user))
    else:
        abort(404)
    if not allowed or not obj.photo or ".." in obj.photo:
        abort(404)
    data = storage.get_bytes(obj.photo)
    mime = mimetypes.guess_type(obj.photo)[0] or ""
    if data is None or not mime.startswith("image/") or mime == "image/svg+xml":
        abort(404)
    return Response(data, mimetype=mime, headers={"Cache-Control": "private, max-age=300",
                                                  "X-Content-Type-Options": "nosniff",
                                                  "Content-Security-Policy": "default-src 'none'"})
