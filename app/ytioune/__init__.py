"""Y-Thioune — application Flask (backend opérationnel + rendu des pages)."""
import logging
import os

from flask import Flask, flash, g, jsonify, redirect, render_template, request, session, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix

from .config import Config, check_production
from .db import Session, advisory_lock, create_all, get_engine, init_engine
from .utils import DomainError

csrf = CSRFProtect()
STARTUP_LOCK = 7340001

# Aucun script tiers ni inline : seuls les fichiers servis par Y-Thioune s'exécutent.
CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdnjs.cloudflare.com",
    "font-src 'self' data: https://fonts.gstatic.com https://cdnjs.cloudflare.com",
    "img-src 'self' data: blob:",
    "media-src 'self' blob:",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "frame-ancestors 'none'",
    "form-action 'self'",
])


def create_app(**overrides):
    cfg = Config(**overrides)
    base = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    app = Flask(__name__, template_folder=os.path.join(base, "templates"), static_folder=os.path.join(base, "static"))
    app.config.update(cfg.as_dict())
    proxies = app.config.get("TRUSTED_PROXY_COUNT", 0)
    if proxies > 0:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=proxies, x_proto=proxies, x_host=proxies)
    os.makedirs(app.config["STORAGE_PATH"], exist_ok=True)
    from .socle import observability, versioning
    observability.install(app, "y-tioune", app.config.get("REDIS_URL"), prefix="ytioune")
    versioning.install(app)
    check_production(app.config)

    init_engine(app.config["DATABASE_URL"], app.config.get("DB_ECHO", False))
    csrf.init_app(app)

    from .web import filters
    filters.register(app)

    from .web.account import bp as account_bp
    from .web.api import bp as api_bp
    from .web.auth import bp as auth_bp
    from .web.merchant import bp as merchant_bp
    from .web.public import bp as public_bp
    from .web.staff import bp as staff_bp
    for blueprint in (public_bp, auth_bp, account_bp, staff_bp, merchant_bp, api_bp):
        app.register_blueprint(blueprint)
    csrf.exempt(api_bp)  # API : jetons (appareils, services, webhooks signés), jamais de cookie de session

    from .models import User

    @app.before_request
    def load_user():
        g.user = None
        uid = session.get("uid")
        if uid:
            user = Session.get(User, uid)
            if user and user.state in ("active", "active_incomplete") and user.password_hash \
                    and session.get("pwd") == user.password_hash[-16:]:
                g.user = user
            else:
                session.clear()
        from .socle import regional
        langs = regional.available(app.config.get("LANGUAGES"))
        g.lang = regional.negotiate(request.headers.get("Accept-Language"), langs,
                                    getattr(g.user, "language", None) or session.get("lang"))
        g.tz = getattr(g.user, "timezone", None) or app.config.get("TIMEZONE", "Africa/Dakar")

    @app.after_request
    def commit_and_secure(response):
        if response.status_code < 400:
            Session.commit()
        else:
            Session.rollback()
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=(), payment=()")
        response.headers.setdefault("Content-Security-Policy", CSP)
        if g.get("user") or request.path.startswith(("/gestion", "/compte", "/commerce", "/api/")):
            response.headers.setdefault("Cache-Control", "no-store")
        if request.is_secure:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response

    @app.teardown_appcontext
    def remove_session(exc=None):
        if exc:
            Session.rollback()
        Session.remove()

    def wants_json():
        return request.path.startswith("/api/") or request.accept_mimetypes.best == "application/json"

    @app.errorhandler(DomainError)
    def domain_error(exc):
        Session.rollback()
        if wants_json():
            return jsonify({"ok": False, "error": {"message": str(exc)}}), exc.status
        if request.method == "GET" and exc.status in (403, 404):
            return render_template("errors/error.html", code=exc.status, message=str(exc)), exc.status
        flash(str(exc), "error")
        ref = request.referrer
        target = ref if ref and ref.startswith(request.host_url) else url_for("public.home")
        return redirect(target)

    @app.errorhandler(CSRFError)
    def csrf_error(exc):
        Session.rollback()
        flash("Votre session a expiré. Merci de recommencer.", "error")
        ref = request.referrer
        return redirect(ref if ref and ref.startswith(request.host_url) else url_for("public.home"))

    for code, message in ((404, "Page introuvable."), (403, "Accès refusé."), (401, "Authentification requise."),
                          (413, "Fichier trop volumineux."), (429, "Trop de tentatives, réessayez plus tard."),
                          (500, "Une erreur interne est survenue.")):
        def handler(exc, code=code, message=message):
            Session.rollback()
            if wants_json():
                return jsonify({"ok": False, "error": {"message": message}}), code
            return render_template("errors/error.html", code=code, message=message), code
        app.register_error_handler(code, handler)

    from .cli import register_cli
    register_cli(app)

    if app.config.get("AUTO_MIGRATE"):
        with app.app_context(), advisory_lock(get_engine(), STARTUP_LOCK):
            initialize(app)
    # Formulaires AJAX (connexion, inscription…) : réponses JSON sans rechargement ; enregistré en dernier pour
    # passer avant les en-têtes de sécurité, qui s'appliquent donc aussi aux réponses JSON.
    from .socle import ajaxforms
    ajaxforms.init_app(app)
    # Compte système « dashwood » : jamais créé à la main, invisible pour les autres utilisateurs.
    from .socle import sysaccount
    from .models import User as _SysUser
    from .utils import DomainError as _SysError
    sysaccount.install(app, _SysUser, _SysError)

    @app.before_request
    def _system_read_only():
        """Compte système « dashwood » : consultation de tout, mais la seule écriture métier permise est la création
        et la gestion du compte propriétaire (plus ses propres réglages de compte)."""
        from flask import g, request
        user = g.get("user")
        if not getattr(user, "is_system", False) or request.method in ("GET", "HEAD", "OPTIONS"):
            return None
        if request.blueprint == "auth" or request.endpoint in ("account.profile", "account.notifications",
                                                                "staff.backups_page"):  # sauvegardes : dashwood seul
            return None
        f = request.form
        if request.endpoint in ("staff.actors", "staff.managers") and f.get("action") == "staff" \
                and f.get("role") == "owner":
            return None
        if request.endpoint == "staff.actor_detail" and f.get("action") in (
                "resend", "active", "disabled", "suspended", "revoke_role"):
            from .db import Session as _S
            from .models import User as _U
            target = _S.get(_U, (request.view_args or {}).get("user_id"))
            if target is not None and any(r.role == "owner" for r in target.roles):
                return None
        from .utils import Forbidden
        raise Forbidden("Le compte système consulte tout mais ne sert qu'à créer et gérer le compte propriétaire.")
    return app


def initialize(app):
    """Schéma, référentiels, compte de direction et (optionnel) données de démonstration. Idempotent."""
    from .services import catalog, identity
    create_all()
    from .services import platform
    platform.upgrade()
    catalog.ensure_units()
    from .services import organization
    organization.ensure_chain_locations()  # stocks commune / quartier de la chaîne verticale
    # Compte système « dashwood » : le propriétaire défini par l'environnement est promu une seule fois.
    from .socle import sysaccount
    # (Y-Tioune) dashwood n'est pas le propriétaire : il crée le compte propriétaire depuis Gestion → Responsables.
    identity.ensure_system_account(app.config)
    identity.activate_complete_profiles()
    if app.config.get("SEED_DEMO") and not app.config.get("TESTING"):
        from .seed import seed_demo
        seed_demo()
    Session.commit()
    Session.remove()
