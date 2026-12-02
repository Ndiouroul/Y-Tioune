"""

Flask application adapter for the Y-Tioune system.



Implements the hexagonal architecture ports using Flask as the

entry point adapter. Connects the web layer to the application use cases

and domain rules.

"""



from __future__ import annotations



import os

from flask import Flask, request, jsonify, render_template, redirect, url_for, session

from datetime import date, datetime

from typing import Dict, Any, Optional


TEMPLATES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates"
)



from ..application.use_cases import (

    inscrire_client,

    demander_pret,

    enregistrer_paiement,

    evaluer_progression_palier,

    appliquer_regles_retard,

    gerer_client_bloqué,

    get_infos_client,

)

from ..domain.prets import get_palier_info

from ..ports import ClientPort, PretPort, PalierPort, DonnéesRelativesPort, StockDisponiblePort



import logging

logger = logging.getLogger(__name__)





def create_app(config=None) -> Flask:

    """Factory de l'application Flask."""



    app = Flask(__name__, template_folder=TEMPLATES_DIR)

    app.config.from_mapping(

        SECRET_KEY="dev",

        MAX_CONTENT_LENGTH=16 * 1024 * 1024,

    )



    if config:

        app.config.update(config)



    # --- Enregistrement des blueprints / routes ---



    @app.route("/")

    def index():

        """Page d'accueil - sélecteur de rôle."""

        return render_template("index.html")



    @app.route("/health")

    def health():

        """Health check minimal (utilisé par Docker)."""

        return jsonify({"status": "ok", "service": "y-tioune-interface"})



    # ============================================================

    # Routes Clients

    # ============================================================



    @app.route("/client/inscrire", methods=["GET", "POST"])

    def client_inscrire():

        """Inscription d'un nouveau client (agent de terrain)."""

        if request.method == "POST":

            nom = request.form.get("nom", "").strip()

            prenom = request.form.get("prenom", "").strip()

            adresse = request.form.get("adresse", "").strip()



            if not nom or not prenom:

                return render_template("clients/inscrire.html", erreur="Nom et prénom requis"), 400



            result = inscrire_client(nom=nom, prenom=prenom, adresse=adresse)

            if result.ok:

                return render_template("clients/inscrire.html",

                                       succes=True,

                                       client=result.data,

                                       palier_info=get_palier_info(0))

            else:

                return render_template("clients/inscrire.html", erreur=result.message), 400

        return render_template("clients/inscrire.html")



    @app.route("/client/<client_id>")

    def client_detail(client_id: str):

        """Page de détail client."""

        # Simuler le chargement depuis la BDD

        result = get_infos_client(

            palier=session.get("client_palier", 0),

            compte_rds=session.get("compte_rds", 0),

            a_pret=session.get("a_pret_en_cours", False),

        )

        return render_template("clients/detail.html",

                               client_id=client_id,

                               infos=result.data)





    # ============================================================

    # Routes Prêts

    # ============================================================



    @app.route("/pret/accorder", methods=["GET", "POST"])

    def pret_accorder():

        """Accorder un prêt à un client."""

        if request.method == "POST":

            client_palier = int(request.form.get("client_palier", 0))

            montant = int(request.form.get("montant", 0))



            # Récupérer le stock disponible (adapter réel à intégrer)

            stock_ok = True  # Placeholder



            result = demander_pret(

                client_palier=client_palier,

                montant_demande=montant,

                a_pret_en_cours=session.get("a_pret_en_cours", False),

                stock_disponible=stock_ok,

                actif_global_valeur=session.get("actif_global", 0),

                prêts_en_cours_total=session.get("pret_total_encours", 0),

            )



            if result.ok:

                session["pret_en_cours"] = result.data

                return render_template("prets/accorder.html",

                                       result=result.data,

                                       palier_info=get_palier_info(client_palier))

            else:

                return render_template("prets/accorder.html",

                erreur=result.message,

                palier=client_palier),

                400

        return render_template("prets/accorder.html")



    @app.route("/pret/paiement", methods=["POST"])

    def pret_paiement():

        """Enregistrer un paiement sur le prêt en cours."""

        montant = int(request.form.get("montant", 0))

        date_paiement = request.form.get("date_paiement", date.today().isoformat())



        if montant <= 0:

            return jsonify({"erreur": "Montant invalide"}), 400



        date_contrat = session.get("pret_en_cours", {}).get("date_contractation", date.today().isoformat())



        result = enregistrer_paiement(

            montant_paye=montant,

            date_paiement=datetime.fromisoformat(date_paiement).date() if date_paiement else date.today(),

            date_contrat=datetime.fromisoformat(date_contrat).date() if date_contrat else date.today(),

        )



        if result.ok:

            # Mettre à jour la session

            session["pret_en_cours"].update(result.data)

            # Vérifier la progression du palier

            if result.data.get("est_en_regle"):

                palier_actuel = session.get("client_palier", 0)

                compte_rds = session.get("compte_rds_consecutifs", 0)

                evaluer_progression_palier(

                    palier_actuel=palier_actuel,

                    nouveau_est_soldé=result.data.get("est_en_regle"),

                    ancien_compte_rds=compte_rds,

                )



            return jsonify({

                "succes": True,

                "message": result.data.get("message", "Paiement enregistré"),

                "est_en_regle": result.data.get("est_en_regle", False),

            })

        else:

            return jsonify({"erreur": result.message}), 400



    @app.route("/pret/retard-semaine")

    def pret_retard_semaine():

        """Point d'entrée pour le traitement hebdomadaire des retards."""

        # Cette route serait appelée par un cron job ou une tâche planifiée

        # Pour l'instant, on retourne les données nécessaires

        palier_actuel = session.get("client_palier", 0)

        jours_ecoule = session.get("jours_sans_paiement", 0)



        result = appliquer_regles_retard(

            palier_actuel=palier_actuel,

            jours_ecoule=jours_ecoule,

        )



        return jsonify(result.data)



    # ============================================================

    # Routes Palier / Niveau de confiance

    # ============================================================



    @app.route("/palier/progression", methods=["POST"])

    def palier_progression():

        """Évaluer la progression de palier après remboursement."""

        palier_actuel = int(request.form.get("palier_actuel", 0))

        est_soldé = request.form.get("soldé_dans_delai", "non") == "oui"

        compte_rds = int(request.form.get("compte_rds", 0))



        result = evaluer_progression_palier(

            palier_actuel=palier_actuel,

            nouveau_est_soldé=est_soldé,

            ancien_compte_rds=compte_rds,

        )



        return jsonify(result.data)



    @app.route("/client/bloquer", methods=["POST"])

    def client_bloquer():

        """Gérer un client bloqué (réhabilitation par admin)."""

        palier_actuel = int(request.form.get("palier", -1))

        dette_soldée = request.form.get("dette_soldée", "non") == "oui"

        admin_autorise = session.get("est_admin", False)



        result = gerer_client_bloqué(

            palier_actuel=palier_actuel,

            dette_soldée=dette_soldée,

            admin_autorise=admin_autorise,

        )



        return jsonify(result.data)



    # ============================================================

    # Routes Tableau de bord

    # ============================================================



    @app.route("/dashboard")

    def dashboard():

        """Tableau de bord RH."""

        client_palier = session.get("client_palier", 0)

        client_info = get_infos_client(

            palier=client_palier,

            compte_rds=session.get("compte_rds", 0),

            a_pret=session.get("a_pret_en_cours", False),

        )



        # Données simulées pour le tableau de bord

        dashboard_data = {

            "client": client_info.data,

            "role": session.get("role", "inconnu"),

            "est_admin": session.get("est_admin", False),

        }



        return render_template("dashboard/index.html", donnees=dashboard_data)



    # ============================================================

    # Gestion de session / rôles

    # ============================================================



    @app.before_request

    def before_request_func():

        """Initialiser la session rôle avant chaque requête."""

        # En production, cette info viendrait de l'authentification

        session.setdefault("role", "invité")

        session.setdefault("est_admin", False)

        session.setdefault("client_palier", 0)

        session.setdefault("compte_rds", 0)

        session.setdefault("a_pret_en_cours", False)

        session.setdefault("client_id", None)



    return app