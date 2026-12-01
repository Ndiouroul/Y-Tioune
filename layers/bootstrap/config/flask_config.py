import os


class FlaskConfig:
    """
    Central configuration for Flask application.
    """

    def __init__(self):

        # =========================
        # CORE
        # =========================
        self.secret_key = os.getenv("SECRET_KEY", "dev_secret")
        self.debug = os.getenv("FLASK_DEBUG", "False") == "True"

        # =========================
        # STORAGE
        # =========================
        self.storage_path = os.getenv("STORAGE_PATH", "/app/storage")

        self._validate()

    # =========================================================
    # VALIDATION
    # =========================================================
    def _validate(self):

        if not self.secret_key:
            raise ValueError("SECRET_KEY is missing")

        if not self.storage_path:
            raise ValueError("STORAGE_PATH is missing")

    # =========================================================
    # DEBUG
    # =========================================================
    def __repr__(self):

        return f"<FlaskConfig debug={self.debug}>"