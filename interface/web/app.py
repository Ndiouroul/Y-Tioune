"""
Adaptateur d'entrée Flask — application « Maison d'incubation » (Y-Tioune).

Sert l'interface et expose les cas d'usage de la couche application.
Le domaine et l'application ne dépendent pas de Flask.
"""

from __future__ import annotations

import csv
import io
import os
from datetime import date, datetime, timedelta

from flask import (
    Flask,
    Response,
    abort,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from ..application import services
from ..domain.hierarchie import statut_commande_libelle
from ..domain.prets import PLAFONDS, get_palier_info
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
    ROLES_COMMANDES,
    ROLES_COMPTABILITE,
    ROLES_GLOBAUX,
    ROLES_INSCRIPTION_CLIENT,
    ROLES_STOCK,
    ROLES_VALIDATION_CLIENT,
    STAFF_ROLES,
    roles_pour,
)
from ..infra import ai, storage
from ..infra.db import (
    Commande,
    Commune,
    Departement,
    FactureFournisseur,
    LigneCommande,
    Pret,
    Produit,
    Quartier,
    SessionLocal,
    Utilisateur,
    init_db,
)
from .auth import login_required, role_label, roles_required

TEMPLATES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates"
)
STATIC_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static"
)


def create_app(config=None) -> Flask:
    app = Flask(__name__, template_folder=TEMPLATES_DIR, static_folder=STATIC_DIR)
    app.config.from_mapping(
        SECRET_KEY=os.getenv("SECRET_KEY", "dev-only-change-me"),
        MAX_CONTENT_LENGTH=16 * 1024 * 1024,
    )
    if config:
        app.config.update(config)

    init_db()

    # --- Session / utilisateur courant -----------------------------------
    @app.before_request
    def _charger_utilisateur():
        g.db = SessionLocal()
        g.user = None
        uid = session.get("user_id")
        if uid:
            g.user = g.db.get(Utilisateur, uid)
            if g.user is None or not g.user.actif:
                session.clear()

    @app.teardown_appcontext
    def _fermer_session(exception=None):
        SessionLocal.remove()

    @app.context_processor
    def _injecter_contexte():
        user = g.get("user")
        nav = []
        if user:
            role = user.role
            nav.append(("dashboard", "Tableau de bord", "dashboard"))
            if role in ROLES_GLOBAUX or role in (
                    ROLE_RESPONSABLE, ROLE_AGENT, ROLE_GERANT,
                    ROLE_RESP_COMMUNE, ROLE_RESP_QUARTIER):
                nav.append(("clients_list", "Clients", "clients_list"))
            if role in ROLES_GLOBAUX or role in (
                    ROLE_RESPONSABLE, ROLE_RESP_QUARTIER, ROLE_RESP_COMMUNE,
                    ROLE_GERANT):
                nav.append(("prets_list", "Prêts", "prets_list"))
                nav.append(("ventes_list", "Ventes", "ventes_list"))
                nav.append(("points_list", "Points de vente", "points_list"))
            if role in ROLES_GLOBAUX or role in (
                    ROLE_RESPONSABLE, ROLE_AGENT, ROLE_GERANT,
                    ROLE_RESP_COMMUNE, ROLE_RESP_QUARTIER):
                nav.append(("produits_list", "Produits", "produits_list"))
                nav.append(("commandes_list", "Commandes", "commandes_list"))
            if role == ROLE_CLIENT:
                nav.append(("catalogue", "Catalogue", "catalogue"))
                nav.append(("commandes_list", "Mes commandes", "commandes_list"))
            if role in ROLES_STOCK:
                nav.append(("stock", "Stock & actif", "stock"))
                nav.append(("factures_list", "Factures", "factures_list"))
                nav.append(("personnel_list", "Personnel", "personnel_list"))
            if role in ROLES_COMPTABILITE:
                nav.append(("comptabilite", "Comptabilité", "comptabilite"))
            if role in (ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_GERANT,
                        ROLE_RESP_COMMUNE):
                nav.append(("hierarchie", "Hiérarchie", "hierarchie"))
            if role in (ROLE_ADMIN, ROLE_RH, ROLE_EXTRA, ROLE_DASH,
                        ROLE_SUPER_ADMIN):
                nav.append(("analyses", "Analyses Extra", "analyses"))
            nav.append(("assistant", "Assistant IA", "assistant"))
            nav.append(("catalogue", "Catalogue", "catalogue"))
            nav.append(("notifications_list", "Notifications", "notifications_list"))
            if role in (ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH, ROLE_GERANT, ROLE_RESP_COMMUNE, ROLE_RESP_QUARTIER):
                nav.append(("commercants_list", "Commerçants", "commercants_list"))
            if role in (ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH, ROLE_GERANT, ROLE_RESP_COMMUNE, ROLE_RESP_QUARTIER, ROLE_RESPONSABLE):
                nav.append(("caisse_list", "Caisse", "caisse_list"))
            if role in ROLES_GLOBAUX:
                nav.append(("audit_list", "Audit", "audit_list"))
        return {
            "current_user": user,
            "role_label": role_label,
            "nav": nav,
            "today": date.today(),
            "current_year": date.today().year,
            "plafonds": PLAFONDS,
            "statut_libelle": statut_commande_libelle,
        }

    # --- Accueil / authentification --------------------------------------
    @app.route("/")
    def index():
        if g.get("user"):
            return redirect(url_for("dashboard"))
        # pas de produits ni stats par défaut ; la page d'accueil affiche la présentation
        return render_template("index.html")

    @app.route("/catalogue-public")
    def catalogue_public():
        produits = services.lister_produits(g.db)
        return render_template("catalogue_public.html", produits=produits)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            username = request.form.get("username", "")
            password = request.form.get("password", "")
            user = services.authentifier(g.db, username, password)
            if user is None:
                flash("Identifiant ou mot de passe incorrect.", "error")
                return render_template("login.html", username=username), 401
            session.clear()
            session["user_id"] = user.id
            session.permanent = True
            next_url = request.args.get("next") or request.form.get("next")
            if next_url and next_url.startswith("/"):
                return redirect(next_url)
            return redirect(url_for("dashboard"))
        return render_template("login.html")

    @app.route("/logout")
    def logout():
        session.clear()
        return redirect(url_for("index"))

    @app.route("/activation/<token>", methods=["GET", "POST"])
    def activation(token: str):
        """Finalisation d'un compte via lien sécurisé (readme_md.md §3)."""
        utilisateur = services.utilisateur_par_token(g.db, token)
        if utilisateur is None:
            flash("Ce lien d'activation est invalide ou a expiré.", "error")
            return render_template("activation.html", utilisateur=None,
                                   token=token), 404
        if request.method == "POST":
            result = services.activer_compte(
                g.db, token,
                password=request.form.get("password", ""),
                confirmation=request.form.get("confirmation", ""),
                nom=request.form.get("nom", ""),
                prenom=request.form.get("prenom", ""),
                telephone=request.form.get("telephone", ""),
                adresse=request.form.get("adresse", ""),
                username=request.form.get("username", ""),
            )
            if result.ok:
                flash(result.message, "success")
                return redirect(url_for("login"))
            flash(result.message, "error")
        return render_template("activation.html", utilisateur=utilisateur,
                               token=token)

    @app.route("/health")
    def health():
        return jsonify({"status": "ok", "service": "y-tioune-interface",
                        "database": "ok"})

    # --- Tableau de bord ---------------------------------------------------
    @app.route("/dashboard")
    @login_required
    def dashboard():
        # Traitement planifié paresseux (en complément du service `scheduler`).
        if g.user.role in ROLES_GLOBAUX:
            services.traiter_retards(g.db)
        stats = services.dashboard_stats(g.db, g.user)
        return render_template("dashboard.html", stats=stats,
                               situation=stats["situation"])

    # --- Clients -----------------------------------------------------------
    def _peut_voir_client(client) -> bool:
        role = g.user.role
        if role in ROLES_GLOBAUX:
            return True
        if role == ROLE_GERANT:
            return (client.point is not None and
                    client.point.departement_id == g.user.departement_id)
        if role == ROLE_RESP_COMMUNE:
            return (client.point is not None and
                    client.point.commune_id == g.user.commune_id)
        if role == ROLE_RESP_QUARTIER:
            return client.quartier_id == g.user.quartier_id
        if role == ROLE_RESPONSABLE:
            return client.point_id is not None and client.point_id == g.user.point_id
        if role == ROLE_AGENT:
            return client.agent_id == g.user.id
        if role == ROLE_CLIENT:
            return client.user_id == g.user.id
        return False

    @app.route("/clients")
    @login_required
    @roles_required(ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH,
                    ROLE_GERANT, ROLE_RESP_COMMUNE, ROLE_RESP_QUARTIER,
                    ROLE_RESPONSABLE, ROLE_AGENT)
    def clients_list():
        clients = services.lister_clients(g.db, g.user)
        actifs = {c.id: services.get_pret_actif(g.db, c.id) for c in clients}
        points = services.lister_points(g.db, g.user)
        quartiers = services.lister_quartiers(g.db, g.user)
        return render_template("clients/list.html", clients=clients, actifs=actifs,
                               points=points, quartiers=quartiers)

    @app.route("/clients/inscrire", methods=["GET", "POST"])
    @login_required
    @roles_required(*ROLES_INSCRIPTION_CLIENT)
    def clients_inscrire():
        points = services.lister_points(g.db, g.user)
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            nom = request.form.get("nom", "").strip()
            prenom = request.form.get("prenom", "").strip()
            adresse = request.form.get("adresse", "").strip()
            telephone = request.form.get("telephone", "").strip()
            point_id = request.form.get("point_id") or (g.user.point_id or None)
            point_id = int(point_id) if point_id else None
            quartier_id = request.form.get("quartier_id") or (g.user.quartier_id or None)
            quartier_id = int(quartier_id) if quartier_id else None

            if not email and (not nom or not prenom):
                flash("Fournissez l'e-mail du client (invitation) ou nom/prénom.", "error")
                return render_template(
                    "clients/inscrire.html", points=points,
                    quartiers=services.lister_quartiers(g.db, g.user)), 400

            ref_profil = storage.save_upload(request.files.get("photo_profil"), "profil")
            ref_identite = storage.save_upload(request.files.get("photo_identite"), "identite")

            result = services.inscrire_client(
                g.db, nom=nom, prenom=prenom, adresse=adresse,
                acteur=g.user, point_id=point_id,
                photo_profil=ref_profil, photo_identite=ref_identite,
                telephone=telephone, quartier_id=quartier_id, email=email,
            )
            if not result.ok:
                flash(result.message, "error")
                return render_template(
                    "clients/inscrire.html", points=points,
                    quartiers=services.lister_quartiers(g.db, g.user)), 400
            msg = result.message
            if result.data and result.data.get("activation_url"):
                msg += f" Lien: {result.data['activation_url']}"
            flash(msg, "success")
            return redirect(url_for("client_detail", client_id=result.data["id"]))

        return render_template("clients/inscrire.html", points=points,
                               quartiers=services.lister_quartiers(g.db, g.user))

    @app.route("/clients/<int:client_id>")
    @login_required
    def client_detail(client_id: int):
        client = services.get_client(g.db, client_id)
        if client is None:
            abort(404)
        if not _peut_voir_client(client):
            abort(403)
        pret_actif = services.get_pret_actif(g.db, client.id)
        historique = services.historique_client(g.db, client.id)
        return render_template(
            "clients/detail.html",
            client=client,
            pret_actif=pret_actif,
            historique=historique,
            palier_info=get_palier_info(client.palier),
            paliers=PLAFONDS,
        )

    @app.route("/clients/<int:client_id>/valider", methods=["POST"])
    @login_required
    @roles_required(*ROLES_VALIDATION_CLIENT)
    def client_valider(client_id: int):
        result = services.valider_client(g.db, client_id, g.user)
        flash(result.message, "success" if result.ok else "error")
        return redirect(url_for("client_detail", client_id=client_id))

    @app.route("/clients/<int:client_id>/rehabiliter", methods=["POST"])
    @login_required
    @roles_required(ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN)
    def client_rehabiliter(client_id: int):
        result = services.rehabiliter_client(g.db, client_id, g.user)
        flash(result.message, "success" if result.ok else "error")
        return redirect(url_for("client_detail", client_id=client_id))

    @app.route("/clients/<int:client_id>/photo/<kind>")
    @login_required
    def client_photo(client_id: int, kind: str):
        client = services.get_client(g.db, client_id)
        if client is None:
            abort(404)
        if not _peut_voir_client(client):
            abort(403)
        reference = services.photo_client(g.db, client_id, kind)
        if not reference:
            abort(404)
        contenu, content_type = storage.read_stored(reference)
        if contenu is None:
            abort(404)
        return Response(contenu, mimetype=content_type or "application/octet-stream")

    # --- Prêts -------------------------------------------------------------
    @app.route("/prets")
    @login_required
    @roles_required(ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH,
                    ROLE_GERANT, ROLE_RESP_COMMUNE, ROLE_RESP_QUARTIER,
                    ROLE_RESPONSABLE)
    def prets_list():
        statut = request.args.get("statut") or None
        prets = services.lister_prets(g.db, g.user, statut=statut)
        return render_template("prets/list.html", prets=prets, statut=statut)

    @app.route("/prets/accorder", methods=["GET", "POST"])
    @login_required
    @roles_required(ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH,
                    ROLE_GERANT, ROLE_RESP_COMMUNE, ROLE_RESP_QUARTIER,
                    ROLE_RESPONSABLE)
    def prets_accorder():
        points = services.lister_points(g.db, g.user)
        point_ids = [p.id for p in points]
        clients = [
            c for c in services.lister_clients(g.db, g.user)
            if c.valide and c.palier >= 0 and services.get_pret_actif(g.db, c.id) is None
        ]
        inventaires = {
            p.id: [
                {"produit": ligne["produit"], "quantite": ligne["quantite"]}
                for ligne in services.inventaire_point(g.db, p.id)
                if ligne["quantite"] > 0
            ]
            for p in points
        }
        situation = services.situation_actif(g.db)

        if request.method == "POST":
            try:
                client_id = int(request.form.get("client_id", 0))
                point_id = int(request.form.get("point_id", 0))
                produit_id = int(request.form.get("produit_id", 0))
                quantite = int(request.form.get("quantite", 0))
            except (TypeError, ValueError):
                flash("Formulaire invalide.", "error")
                return render_template("prets/accorder.html", points=points,
                                       clients=clients, inventaires=inventaires,
                                       situation=situation), 400

            result = services.accorder_pret(
                g.db, client_id=client_id, point_id=point_id,
                produit_id=produit_id, quantite=quantite, acteur=g.user)
            if result.ok:
                services.journaliser(g.db, "pret.accorder", g.user, "pret", result.data.get("pret_id"), str(result.data))
            if not result.ok:
                flash(result.message, "error")
                return render_template("prets/accorder.html", points=points,
                                       clients=clients, inventaires=inventaires,
                                       situation=situation), 400
            flash(f"{result.message} — {result.data['montant']} F, "
                  f"échéance {result.data['date_echeance']}.", "success")
            return redirect(url_for("pret_detail", pret_id=result.data["pret_id"]))

        return render_template("prets/accorder.html", points=points,
                               clients=clients, inventaires=inventaires,
                               situation=situation)

    @app.route("/prets/<int:pret_id>")
    @login_required
    def pret_detail(pret_id: int):
        pret = g.db.get(Pret, pret_id)
        if pret is None:
            abort(404)
        if not _peut_voir_client(pret.client):
            abort(403)
        return render_template("prets/detail.html", pret=pret,
                               palier_info=get_palier_info(pret.client.palier))

    @app.route("/prets/<int:pret_id>/paiement", methods=["POST"])
    @login_required
    @roles_required(ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH,
                    ROLE_GERANT, ROLE_RESP_COMMUNE, ROLE_RESP_QUARTIER,
                    ROLE_RESPONSABLE)
    def pret_paiement(pret_id: int):
        try:
            montant = int(request.form.get("montant", 0))
        except (TypeError, ValueError):
            flash("Montant invalide.", "error")
            return redirect(url_for("pret_detail", pret_id=pret_id))
        date_txt = request.form.get("date_paiement")
        try:
            date_paiement = (datetime.strptime(date_txt, "%Y-%m-%d").date()
                             if date_txt else date.today())
        except ValueError:
            date_paiement = date.today()

        result = services.enregistrer_paiement(
            g.db, pret_id=pret_id, montant=montant,
            date_paiement=date_paiement, acteur=g.user)
        if result.ok:
            services.journaliser(g.db, "pret.paiement", g.user, "pret", pret_id, str(montant))
        flash(result.message, "success" if result.ok else "error")
        return redirect(url_for("pret_detail", pret_id=pret_id))

    # --- Points de vente ---------------------------------------------------
    @app.route("/points")
    @login_required
    @roles_required(ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH,
                    ROLE_GERANT, ROLE_RESP_COMMUNE, ROLE_RESP_QUARTIER,
                    ROLE_RESPONSABLE)
    def points_list():
        points = services.lister_points(g.db, g.user)
        inventaires = {p.id: services.inventaire_point(g.db, p.id) for p in points}
        produits = services.lister_produits(g.db)
        responsables = [
            u for u in services.lister_utilisateurs(g.db, g.user)
            if u.role == ROLE_RESPONSABLE
        ] if g.user.role in ROLES_STOCK else []
        return render_template(
            "points/list.html", points=points, inventaires=inventaires,
            produits=produits, responsables=responsables,
            departements=services.lister_departements(g.db, g.user),
            communes=services.lister_communes(g.db, g.user),
            quartiers=services.lister_quartiers(g.db, g.user))

    @app.route("/points/nouveau", methods=["POST"])
    @login_required
    @roles_required(*ROLES_STOCK)
    def point_nouveau():
        def _id(name):
            valeur = request.form.get(name)
            return int(valeur) if valeur else None
        result = services.creer_point(
            g.db, nom=request.form.get("nom", ""),
            adresse=request.form.get("adresse", ""), acteur=g.user,
            departement_id=_id("departement_id"),
            commune_id=_id("commune_id"),
            quartier_id=_id("quartier_id"))
        flash(result.message, "success" if result.ok else "error")
        return redirect(url_for("points_list"))

    @app.route("/points/<int:point_id>/approvisionner", methods=["POST"])
    @login_required
    @roles_required(*ROLES_STOCK)
    def point_approvisionner(point_id: int):
        try:
            produit_id = int(request.form.get("produit_id", 0))
            quantite = int(request.form.get("quantite", 0))
        except (TypeError, ValueError):
            flash("Formulaire invalide.", "error")
            return redirect(url_for("points_list"))
        result = services.approvisionner_point(
            g.db, point_id, produit_id, quantite, g.user)
        flash(result.message, "success" if result.ok else "error")
        return redirect(url_for("points_list"))

    @app.route("/points/<int:point_id>/responsable", methods=["POST"])
    @login_required
    @roles_required(*ROLES_STOCK)
    def point_responsable(point_id: int):
        try:
            user_id = int(request.form.get("user_id", 0))
        except (TypeError, ValueError):
            flash("Responsable invalide.", "error")
            return redirect(url_for("points_list"))
        result = services.affecter_responsable(g.db, point_id, user_id, g.user)
        flash(result.message, "success" if result.ok else "error")
        return redirect(url_for("points_list"))

    # --- Produits ----------------------------------------------------------
    @app.route("/produits", methods=["GET", "POST"])
    @login_required
    @roles_required(ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH,
                    ROLE_GERANT, ROLE_RESP_COMMUNE, ROLE_RESP_QUARTIER,
                    ROLE_RESPONSABLE, ROLE_AGENT)
    def produits_list():
        if request.method == "POST":
            if g.user.role not in (ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH):
                abort(403)
            try:
                result = services.creer_produit(
                    g.db,
                    nom=request.form.get("nom", ""),
                    categorie=request.form.get("categorie", "denrée"),
                    prix_achat=int(request.form.get("prix_achat", 0)),
                    prix_vente=int(request.form.get("prix_vente", 0)),
                    stock_global=int(request.form.get("stock_global", 0)),
                    acteur=g.user,
                )
            except (TypeError, ValueError):
                flash("Valeurs invalides.", "error")
                return redirect(url_for("produits_list"))
            flash(result.message, "success" if result.ok else "error")
            return redirect(url_for("produits_list"))

        produits = services.lister_produits(g.db)
        return render_template("produits/list.html", produits=produits)

    @app.route("/api/v1/health")
    def api_health():
        return jsonify({"status": "ok", "service": "y-tioune-interface"})

    @app.route("/api/v1/catalogue")
    def api_catalogue():
        produits = services.lister_produits(g.db)
        return jsonify({"items": [
            {"id": p.id, "nom": p.nom, "categorie": p.categorie, "prix_vente": p.prix_vente,
             "prix_achat": p.prix_achat, "stock_global": p.stock_global, "unite_base": p.unite_base}
            for p in produits
        ]})

    @app.route("/api/v1/stats")
    @login_required
    @roles_required(*ROLES_GLOBAUX)
    def api_stats():
        return jsonify(services.dashboard_stats(g.db, g.user))

    @app.route("/notifications")
    @login_required
    def notifications_list():
        notifs = services.lister_notifications(g.db, g.user)
        return render_template("notifications.html", notifications=notifs)

    @app.route("/notifications/<int:notif_id>/lire", methods=["POST"])
    @login_required
    def notification_lire(notif_id: int):
        services.marquer_notification_lue(g.db, notif_id, g.user)
        return redirect(request.referrer or url_for("notifications_list"))

    @app.route("/audit")
    @login_required
    @roles_required(*ROLES_GLOBAUX)
    def audit_list():
        logs = services.lister_audit(g.db)
        return render_template("audit.html", logs=logs)

    @app.route("/commercants", methods=["GET", "POST"])
    @login_required
    @roles_required(ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH, ROLE_GERANT, ROLE_RESP_COMMUNE, ROLE_RESP_QUARTIER)
    def commercants_list():
        if request.method == "POST":
            result = services.creer_merchant(
                g.db,
                nom=request.form.get("nom", ""),
                type_commercant=request.form.get("type_commercant", "revendeur_direct"),
                contact=request.form.get("contact", ""),
                telephone=request.form.get("telephone", ""),
                adresse=request.form.get("adresse", ""),
                point_id=int(request.form.get("point_id")) if request.form.get("point_id") else None,
                plafond_credit=int(request.form.get("plafond_credit") or 0),
                acteur=g.user,
            )
            flash(result.message, "success" if result.ok else "error")
            return redirect(url_for("commercants_list"))
        return render_template("commercants.html", merchants=services.lister_merchants(g.db),
                               points=services.lister_points(g.db, g.user))

    @app.route("/caisse", methods=["GET", "POST"])
    @login_required
    @roles_required(ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH, ROLE_GERANT, ROLE_RESP_COMMUNE, ROLE_RESP_QUARTIER, ROLE_RESPONSABLE)
    def caisse_list():
        if request.method == "POST":
            action = request.form.get("action")
            if action == "ouvrir":
                result = services.ouvrir_caisse(g.db, int(request.form.get("point_id", 0)),
                                                int(request.form.get("ouverture_montant") or 0), g.user)
            else:
                result = services.cloturer_caisse(g.db, int(request.form.get("session_id", 0)),
                                                  int(request.form.get("cloture_montant") or 0),
                                                  request.form.get("note", ""), g.user)
            flash(result.message, "success" if result.ok else "error")
            return redirect(url_for("caisse_list"))
        return render_template("caisse.html", sessions=services.lister_caisses(g.db, g.user),
                               points=services.lister_points(g.db, g.user))

    @app.route("/clients/<int:client_id>/telephone", methods=["POST"])
    @login_required
    @roles_required(ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH, ROLE_GERANT, ROLE_RESP_COMMUNE, ROLE_RESP_QUARTIER, ROLE_RESPONSABLE, ROLE_AGENT, ROLE_CLIENT)
    def client_telephone(client_id: int):
        action = request.form.get("action")
        if action == "verifier":
            result = services.verifier_telephone(g.db, client_id, request.form.get("code", ""), g.user)
        else:
            result = services.demander_verification_telephone(g.db, client_id, request.form.get("telephone", ""), g.user)
        flash(result.message, "success" if result.ok else "error")
        return redirect(request.referrer or url_for("client_detail", client_id=client_id))

    # --- Ventes ------------------------------------------------------------
    @app.route("/ventes", methods=["GET", "POST"])
    @login_required
    @roles_required(ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH,
                    ROLE_GERANT, ROLE_RESP_COMMUNE, ROLE_RESP_QUARTIER,
                    ROLE_RESPONSABLE)
    def ventes_list():
        points = services.lister_points(g.db, g.user)
        inventaires = {p.id: services.inventaire_point(g.db, p.id) for p in points}
        clients = services.lister_clients(g.db, g.user)

        if request.method == "POST":
            try:
                point_id = int(request.form.get("point_id", 0))
                produit_id = int(request.form.get("produit_id", 0))
                quantite = int(request.form.get("quantite", 0))
                client_id = request.form.get("client_id")
                client_id = int(client_id) if client_id else None
            except (TypeError, ValueError):
                flash("Formulaire invalide.", "error")
                return redirect(url_for("ventes_list"))
            result = services.enregistrer_vente(
                g.db, point_id, produit_id, quantite, client_id, g.user)
            flash(result.message, "success" if result.ok else "error")
            return redirect(url_for("ventes_list"))

        ventes = services.lister_ventes(g.db, g.user)
        return render_template("ventes/list.html", ventes=ventes, points=points,
                               inventaires=inventaires, clients=clients)

    # --- Personnel ---------------------------------------------------------
    @app.route("/personnel", methods=["GET", "POST"])
    @login_required
    @roles_required(ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH,
                    ROLE_GERANT, ROLE_RESP_COMMUNE, ROLE_RESP_QUARTIER)
    def personnel_list():
        if request.method == "POST":
            try:
                point_id = request.form.get("point_id")
                point_id = int(point_id) if point_id else None
                def _id(name):
                    valeur = request.form.get(name)
                    return int(valeur) if valeur else None
                result = services.creer_utilisateur(
                    g.db,
                    role=request.form.get("role", ""),
                    username=request.form.get("username", ""),
                    password=request.form.get("password", ""),
                    nom=request.form.get("nom", ""),
                    prenom=request.form.get("prenom", ""),
                    email=request.form.get("email", ""),
                    telephone=request.form.get("telephone", ""),
                    adresse=request.form.get("adresse", ""),
                    point_id=point_id,
                    departement_id=_id("departement_id"),
                    commune_id=_id("commune_id"),
                    quartier_id=_id("quartier_id"),
                    acteur=g.user,
                )
            except (TypeError, ValueError):
                flash("Formulaire invalide.", "error")
                return redirect(url_for("personnel_list"))
            flash(result.message, "success" if result.ok else "error")
            if result.ok:
                flash(
                    "Lien d'activation à transmettre : "
                    f"{result.data.get('activation_url')}",
                    "info")
            return redirect(url_for("personnel_list"))

        personnel = services.lister_utilisateurs(g.db, g.user)
        points = services.lister_points(g.db, g.user)
        roles_disponibles = [r for r in roles_pour(g.user.role)
                             if r != ROLE_CLIENT]
        nominations = services.lister_nominations_en_attente(g.db, g.user)
        return render_template(
            "personnel/list.html", personnel=personnel, points=points,
            roles_disponibles=roles_disponibles, max_extra=MAX_EXTRA_ACCOUNTS,
            nominations=nominations,
            departements=services.lister_departements(g.db, g.user),
            communes=services.lister_communes(g.db, g.user),
            quartiers=services.lister_quartiers(g.db, g.user))

    @app.route("/personnel/<int:user_id>/valider", methods=["POST"])
    @login_required
    @roles_required(ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN)
    def personnel_valider(user_id: int):
        result = services.valider_nomination(g.db, user_id, g.user)
        flash(result.message, "success" if result.ok else "error")
        return redirect(url_for("personnel_list"))

    # --- Stock & actif -----------------------------------------------------
    @app.route("/stock")
    @login_required
    @roles_required(*ROLES_STOCK)
    def stock():
        produits = services.lister_produits(g.db)
        points = services.lister_points(g.db, g.user)
        inventaires = {p.id: services.inventaire_point(g.db, p.id) for p in points}
        situation = services.situation_actif(g.db)
        mouvements = services.lister_mouvements_stock(g.db, limite=50)
        return render_template("stock.html", produits=produits, points=points,
                               inventaires=inventaires, situation=situation,
                               mouvements=mouvements)

    # --- Analyses socio-économiques (Extra) --------------------------------
    @app.route("/analyses")
    @login_required
    @roles_required(ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH, ROLE_EXTRA)
    def analyses():
        jours = request.args.get("jours", "30")
        periode = None if jours in ("all", "") else int(jours)
        donnees = services.analyses_socio_economiques(g.db, periode)
        return render_template("analyses.html", donnees=donnees, jours=jours)

    @app.route("/analyses/export.csv")
    @login_required
    @roles_required(ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_RH, ROLE_EXTRA)
    def analyses_export():
        jours = request.args.get("jours", "30")
        periode = None if jours in ("all", "") else int(jours)
        donnees = services.analyses_socio_economiques(g.db, periode)
        output = io.StringIO()
        writer = csv.writer(output, delimiter=";")
        writer.writerow(["Produit", "Catégorie", "Quantité", "Montant (F)",
                         "Acheteurs", "% acheteurs", "Besoin estimé"])
        for ligne in donnees["produits"]:
            writer.writerow([
                ligne["produit"], ligne["categorie"], ligne["quantite"],
                ligne["montant"], ligne["acheteurs"],
                ligne["pourcentage_acheteurs"], ligne["besoin_estime"],
            ])
        data = "\ufeff" + output.getvalue()
        return Response(
            data, mimetype="text/csv; charset=utf-8",
            headers={"Content-Disposition":
                     "attachment; filename=analyses_socio_economiques.csv"},
        )

    # --- Traitement planifié (déclenchement manuel admin) ------------------
    @app.route("/taches/retards", methods=["POST"])
    @login_required
    @roles_required(ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN)
    def tache_retards():
        bilan = services.traiter_retards(g.db)
        flash(
            f"Traitement des retards : {bilan['traites']} prêt(s) examiné(s), "
            f"{bilan['retrogrades']} rétrogradation(s), {bilan['bloques']} blocage(s).",
            "success")
        return redirect(url_for("dashboard"))

    # --- Hiérarchie territoriale (readme_md.md §3) ------------------------
    @app.route("/hierarchie", methods=["GET", "POST"])
    @login_required
    @roles_required(ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_GERANT,
                    ROLE_RESP_COMMUNE)
    def hierarchie():
        if request.method == "POST":
            action = request.form.get("action", "")
            def _id(name):
                valeur = request.form.get(name)
                return int(valeur) if valeur else None
            if action == "departement":
                result = services.creer_departement(
                    g.db, request.form.get("nom", ""),
                    request.form.get("code", ""), g.user)
            elif action == "commune":
                result = services.creer_commune(
                    g.db, request.form.get("nom", ""),
                    _id("departement_id") or 0, g.user)
            elif action == "quartier":
                result = services.creer_quartier(
                    g.db, request.form.get("nom", ""),
                    _id("commune_id") or 0, g.user)
            elif action == "affecter":
                result = services.affecter_autorite(
                    g.db, request.form.get("niveau", ""),
                    _id("zone_id") or 0, _id("user_id") or 0, g.user)
            else:
                flash("Action inconnue.", "error")
                return redirect(url_for("hierarchie"))
            flash(result.message, "success" if result.ok else "error")
            return redirect(url_for("hierarchie"))

        departements = services.lister_departements(g.db, g.user)
        communes = services.lister_communes(g.db, g.user)
        quartiers = services.lister_quartiers(g.db, g.user)
        utilisateurs = services.lister_utilisateurs(g.db, g.user)
        return render_template(
            "hierarchie.html", departements=departements, communes=communes,
            quartiers=quartiers, utilisateurs=utilisateurs)

    # --- Factures fournisseurs (readme_md.md §5) --------------------------
    @app.route("/factures", methods=["GET", "POST"])
    @login_required
    @roles_required(*ROLES_STOCK)
    def factures_list():
        if request.method == "POST":
            lignes = []
            for index in range(1, 6):
                designation = (request.form.get(f"designation_{index}") or "").strip()
                produit_id = request.form.get(f"produit_id_{index}") or None
                if not designation and not produit_id:
                    continue
                try:
                    lignes.append({
                        "designation": designation,
                        "produit_id": int(produit_id) if produit_id else None,
                        "nombre_colis": int(request.form.get(f"nombre_colis_{index}") or 0),
                        "contenu_par_colis": float(request.form.get(f"contenu_{index}") or 0),
                        "unite_base": request.form.get(f"unite_{index}") or "pièce",
                        "cout_total": int(request.form.get(f"cout_{index}") or 0),
                        "categorie": request.form.get(f"categorie_{index}") or "denrée",
                        "marge_pct": float(request.form.get(f"marge_{index}") or 0),
                    })
                except (TypeError, ValueError):
                    flash("Ligne de facture invalide.", "error")
                    return redirect(url_for("factures_list"))
            date_txt = request.form.get("date_facture")
            try:
                date_facture = (datetime.strptime(date_txt, "%Y-%m-%d").date()
                                if date_txt else date.today())
            except ValueError:
                date_facture = date.today()
            result = services.creer_facture(
                g.db, request.form.get("fournisseur", ""),
                request.form.get("reference", ""), lignes, g.user, date_facture)
            flash(result.message, "success" if result.ok else "error")
            return redirect(url_for("factures_list"))

        factures = services.lister_factures(g.db, g.user)
        produits = services.lister_produits(g.db)
        return render_template("factures.html", factures=factures,
                               produits=produits)

    @app.route("/factures/<int:facture_id>")
    @login_required
    @roles_required(*ROLES_STOCK)
    def facture_detail(facture_id: int):
        facture = services.facture_detail(g.db, facture_id)
        if facture is None:
            abort(404)
        return render_template("facture_detail.html", facture=facture)

    # --- Catalogue et commandes (readme_md.md §4.A) -----------------------
    @app.route("/catalogue", methods=["GET", "POST"])
    @login_required
    @roles_required(ROLE_CLIENT, ROLE_DASH, ROLE_SUPER_ADMIN, ROLE_ADMIN,
                    ROLE_RH, ROLE_AGENT, ROLE_GERANT, ROLE_RESP_COMMUNE,
                    ROLE_RESP_QUARTIER, ROLE_RESPONSABLE)
    def catalogue():
        points = services.lister_points(g.db, g.user)
        lignes = services.catalogue_client(g.db, g.user)
        clients = services.lister_clients(g.db, g.user)

        if request.method == "POST":
            try:
                point_id = int(request.form.get("point_id", 0))
            except (TypeError, ValueError):
                flash("Point de vente invalide.", "error")
                return redirect(url_for("catalogue"))
            client_id = request.form.get("client_id")
            if g.user.role == ROLE_CLIENT:
                client = (g.db.query(services.Client)
                          .filter(services.Client.user_id == g.user.id).first())
                client_id = client.id if client else None
            client_id = int(client_id) if client_id else None
            if not client_id:
                flash("Sélectionnez un client.", "error")
                return redirect(url_for("catalogue"))

            demandes = []
            for ligne in lignes:
                if ligne["point"].id != point_id:
                    continue
                produit_id = ligne["produit"].id
                try:
                    quantite = int(
                        request.form.get(f"qte_{point_id}_{produit_id}") or 0)
                except (TypeError, ValueError):
                    quantite = 0
                if quantite > 0:
                    demandes.append({"produit_id": produit_id,
                                     "quantite": quantite})
            if not demandes:
                flash("Ajoutez au moins un produit au panier.", "error")
                return redirect(url_for("catalogue"))

            result = services.creer_commande(
                g.db, client_id, point_id, demandes, g.user,
                note=request.form.get("note", ""))
            flash(result.message, "success" if result.ok else "error")
            return redirect(url_for("commandes_list"))

        return render_template("catalogue.html", points=points, lignes=lignes,
                               clients=clients)

    @app.route("/commandes")
    @login_required
    def commandes_list():
        statut = request.args.get("statut") or None
        commandes = services.lister_commandes(g.db, g.user, statut=statut)
        return render_template("commandes.html", commandes=commandes,
                               statut=statut)

    @app.route("/commandes/<int:commande_id>/<action>", methods=["POST"])
    @login_required
    def commande_action(commande_id: int, action: str):
        cible = {
            "valider": "validee",
            "preparer": "prete",
            "retirer": "retiree",
            "annuler": "annulee",
        }.get(action)
        if cible is None:
            abort(404)
        result = services.changer_statut_commande(
            g.db, commande_id, cible, g.user)
        if result.ok:
            services.journaliser(g.db, f"commande.{cible}", g.user, "commande", commande_id, result.message)
        flash(result.message, "success" if result.ok else "error")
        return redirect(request.referrer or url_for("commandes_list"))

    # --- Assistant IA conversationnel (readme_md.md §6) -------------------
    @app.route("/assistant", methods=["GET", "POST"])
    @login_required
    def assistant():
        historique = session.get("assistant_history", [])
        if request.method == "POST":
            question = (request.form.get("question") or "").strip()
            if question:
                contexte = services.contexte_catalogue(g.db, g.user)
                resultat = ai.repondre(question, contexte, historique)
                historique.append({"role": "user", "content": question})
                historique.append({"role": "assistant",
                                   "content": resultat["reponse"]})
                historique = historique[-12:]
                session["assistant_history"] = historique
                session["assistant_source"] = resultat["source"]
            return redirect(url_for("assistant"))
        return render_template(
            "assistant.html", historique=historique,
            source=session.get("assistant_source"),
            ia_distante=ai.service_disponible())

    @app.route("/assistant/reinitialiser", methods=["POST"])
    @login_required
    def assistant_reinitialiser():
        session.pop("assistant_history", None)
        session.pop("assistant_source", None)
        return redirect(url_for("assistant"))

    # --- Comptabilité consolidée (readme_md.md §7) ------------------------
    @app.route("/comptabilite")
    @login_required
    @roles_required(*ROLES_COMPTABILITE)
    def comptabilite():
        resume = services.resume_comptabilite(g.db)
        factures = services.lister_factures(g.db, g.user, limite=10)
        return render_template("comptabilite.html", resume=resume,
                               factures=factures)

    # --- Erreurs -----------------------------------------------------------
    @app.errorhandler(403)
    def forbidden(_):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(_):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def server_error(_):
        return render_template("errors/500.html"), 500

    return app
