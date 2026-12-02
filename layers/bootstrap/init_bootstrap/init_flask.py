from config.flask_config import FlaskConfig
from factory.factory_flask import FlaskFactory


class FlaskInitializer:
    """
    Bootstrap initializer for Flask application.
    """

    def __init__(self):

        self.config = FlaskConfig()
        self.app = FlaskFactory.create_app(self.config)

    # =========================================================
    # REGISTER INFRA (HOOK POINT)
    # =========================================================
    def attach_infra(self, infra):

        """
        Inject external services into Flask app context.
        Example: postgres, redis, seaweed, etc.
        """

        for key, value in infra.items():
            setattr(self.app, key, value)

        print("🔗 Infrastructure attached to Flask app")

    # =========================================================
    # HEALTH CHECK
    # =========================================================
    def health_check(self):

        print("🔍 Flask health check...")

        @self.app.route("/health")
        def health():
            return {"status": "ok"}

    # =========================================================
    # RUN
    # =========================================================
    def run(self):

        print("🚀 Starting Flask initialization...")

        self.health_check()

        print("🎉 Flask app ready")

        return self.app