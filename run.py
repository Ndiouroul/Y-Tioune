# run.py
import os
import sys


def main():
    # Permet de savoir quel rôle prend ce conteneur (ex: COMPONENT=flask_app dans ton docker-compose)
    component = os.getenv("COMPONENT", "layers/bootstrap").lower()

    print(f"=== [DASH ENGINE] Lancement du composant : {component.upper()} ===")

    if component == "init_bootstrap":
        from bootstrap import run_bootstrap
        run_bootstrap()
        sys.exit(0)

    elif component == "flask_app":
        print(" -> Initialisation de la Gateway Web & Flux Temps Réel...")

        # Importation dynamique de Flask et de tes fichiers de config joints
        from layers.flask_app import Flask
        from config.flask_config import FlaskConfig  # renommé en interne pour éviter le conflit avec le package flask_app
        from socketio import socketio

        app = Flask(__name__)

        # Application des paramètres de ta classe FlaskConfig
        app.config["SECRET_KEY"] = FlaskConfig.SECRET_KEY
        app.config["MAX_CONTENT_LENGTH"] = FlaskConfig.MAX_CONTENT_LENGTH
        FlaskConfig.setup_logging(app)

        # Association de SocketIO (configuré avec cors_allowed_origins="*")
        socketio.init_app(app)

        print("🚀 Serveur Flask + SocketIO en écoute sur le port 5000...")
        socketio.run(app, host="0.0.0.0", port=5000, debug=FlaskConfig.DEBUG)

    elif component in ["ingestion", "processing", "training", "inference"]:
        print(f" -> Démarrage de la boucle d'exécution infinie du Worker : {component}")
        # C'est ici qu'on viendra brancher l'écoute des topics Redpanda ou le calcul tensoriel
        try:
            # Code d'attente générique pour le moment pour poser les bases
            import time
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            print(f"Arrêt du worker {component}.")

    else:
        print(f"[❌] Erreur : COMPONENT '{component}' inconnu par le point d'entrée run.py.")
        sys.exit(1)


if __name__ == "__main__":
    main()