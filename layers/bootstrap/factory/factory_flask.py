from layers.flask_app import Flask


class FlaskFactory:
    """
    Factory for Flask application.
    """

    @staticmethod
    def create_app(config):
        """
        Create Flask app instance.
        """

        app = Flask(__name__)

        # =========================
        # CONFIGURATION
        # =========================
        app.config["SECRET_KEY"] = config.secret_key
        app.config["DEBUG"] = config.debug
        app.config["STORAGE_PATH"] = config.storage_path

        return app