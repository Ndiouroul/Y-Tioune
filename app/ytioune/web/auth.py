"""Connexion, activation (lien email), mot de passe. Pas d'inscription libre (§3.2)."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for

from ..services import identity
from ..utils import DomainError
from .helpers import auth_limiter, base_url, client_ip, login_account_limiter, login_ip_limiter, safe_next

bp = Blueprint("auth", __name__)


def login_session(user):
    session.clear()
    session.permanent = True
    session["uid"] = user.id
    session["pwd"] = user.password_hash[-16:]


def home_for(user):
    from ..services import access
    if user.state != "active":
        return url_for("account.profile")
    if access.is_staff(user):
        return url_for("staff.home")
    if access.merchant_for(user):
        return url_for("merchant.home")
    return url_for("account.home")


@bp.route("/connexion", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(home_for(g.user))
    if request.method == "POST":
        ip = client_ip()
        account_key = f"{ip}:{(request.form.get('identifier') or '').strip().lower()[:120]}"
        if login_ip_limiter.blocked(ip) or login_account_limiter.blocked(account_key):
            abort(429)
        try:
            user = identity.authenticate(request.form.get("identifier"), request.form.get("password"))
        except DomainError:
            login_ip_limiter.hit(ip)
            login_account_limiter.hit(account_key)
            raise
        login_account_limiter.reset(account_key)
        login_session(user)
        flash(f"Bienvenue, {user.first_name or user.pseudo} !", "success")
        return redirect(safe_next(request.form.get("next")) or home_for(user))
    return render_template("auth/login.html", next=request.args.get("next", ""))


@bp.route("/deconnexion", methods=["POST"])
def logout():
    session.clear()
    flash("Vous êtes déconnecté.", "info")
    return redirect(url_for("public.home"))


@bp.route("/activation/<token>", methods=["GET", "POST"])
def activate(token):
    """La personne choisit elle-même son pseudonyme et son mot de passe (§3.2, étape 6)."""
    try:
        _, user = identity.get_activation(token)
    except DomainError as exc:
        return render_template("auth/link_invalid.html", message=str(exc), resend_token=token), 400
    if request.method == "POST":
        auth_limiter.check(f"activate:{client_ip()}")
        user = identity.activate(token, request.form.get("pseudo"), request.form.get("password"),
                                 request.form.get("password2"))
        login_session(user)
        flash("Compte activé. Complétez votre profil : photo, nom et téléphone.", "success")
        return redirect(url_for("account.profile"))
    return render_template("auth/activate.html", email=user.email)


RESEND_MESSAGE = ("Si un compte en attente d'activation correspond, un nouveau lien vient d'être envoyé à son adresse "
                  "email. Pensez à vérifier les courriers indésirables.")


@bp.route("/activation/<token>/nouveau-lien", methods=["POST"])
def activation_resend_token(token):
    """Lien expiré ou remplacé : un nouveau lien est envoyé à l'adresse du compte."""
    auth_limiter.check(f"resend:{client_ip()}")
    identity.resend_from_token(token, base_url())
    flash(RESEND_MESSAGE, "info")
    return redirect(url_for("auth.login"))


@bp.route("/activation/renvoyer", methods=["GET", "POST"])
def activation_resend():
    """« Je n'ai pas reçu mon lien d'activation » : nouvel envoi à partir de l'adresse email."""
    if request.method == "POST":
        auth_limiter.check(f"resend:{client_ip()}")
        identity.resend_by_email(request.form.get("email"), base_url())
        flash(RESEND_MESSAGE, "info")
        return redirect(url_for("auth.login"))
    return render_template("auth/activation_resend.html")


@bp.route("/mot-de-passe/oublie", methods=["GET", "POST"])
def forgot():
    if request.method == "POST":
        auth_limiter.check(f"reset:{client_ip()}")
        identity.request_password_reset(request.form.get("identifier"), base_url())
        return render_template("auth/check_email.html")
    return render_template("auth/forgot.html")


@bp.route("/mot-de-passe/reinitialiser/<token>", methods=["GET", "POST"])
def reset(token):
    if request.method == "POST":
        auth_limiter.check(f"reset-do:{client_ip()}")
        try:
            identity.reset_password(token, request.form.get("password"), request.form.get("password2"))
        except DomainError as exc:
            if "lien" in str(exc):
                return render_template("auth/link_invalid.html", message=str(exc)), 400
            raise
        session.clear()
        flash("Mot de passe modifié. Vous pouvez vous connecter.", "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/reset.html")
