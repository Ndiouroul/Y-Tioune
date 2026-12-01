import os
from flask_wtf.csrf import CSRFProtect  # 🔐 Import de la protection CSRF
from bootstrap_flask.config.flask_config import FlaskConfig
from bootstrap_flask.factory.factory_flask import FlaskFactory


class FlaskInitializer:
    """
    Bootstrap initializer for Flask application.
    """

    def __init__(self):
        self.config = FlaskConfig()

        # Configuration des dossiers templates et static
        base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        self.config.template_folder = os.path.join(base_dir, "templates")
        self.config.static_folder = os.path.join(base_dir, "static")

        self.app = FlaskFactory.create_app(self.config)

        # 🔐 Initialisation globale du CSRF
        self.csrf = CSRFProtect()

    # REGISTER INFRA (HOOK POINT)
    def attach_infra(self, infra):
        for key, value in infra.items():
            setattr(self.app, key, value)
        print("🔗 Infrastructure attached to Flask app")

    # HEALTH CHECK
    def health_check(self):
        print("🔍 Flask health check...")

        # Note : Par défaut, la route /health étant un GET, elle est ignorée par le CSRF (ce qui est parfait)
        @self.app.route("/health")
        def health():
            return {"status": "ok"}

    # RUN
    def run(self):
        print("🚀 Starting Flask initialization...")

        # Configurer la clé secrète sur l'application Flask pour que le CSRF fonctionne
        self.app.config["SECRET_KEY"] = self.config.secret_key

        # Enclencher la protection CSRF sur l'application
        self.csrf.init_app(self.app)
        print("🔐 CSRF Protection enabled globally")

        self.health_check()

        print("🎉 Flask app ready")

        return self.app