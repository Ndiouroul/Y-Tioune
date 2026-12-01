# Dans votre fichier de configuration (ex: bootstrap_flask/config/socketio.py)
import os


class SocketConfig:
    """
    Configuration for real-time Socket.IO system.
    """

    def __init__(self):

        # =========================
        # SOCKET SERVER SETTINGS
        # =========================
        # ✅ Changement de la valeur par défaut à "threading"
        self.async_mode = os.getenv("SOCKET_ASYNC_MODE", "threading")

        self.cors_allowed_origins = os.getenv(
            "SOCKET_CORS",
            "*"
        )

        self._validate()

    # =========================================================
    # VALIDATION
    # =========================================================
    def _validate(self):

        if not self.async_mode:
            raise ValueError("SOCKET_ASYNC_MODE is missing")

        # Optionnel : Empêcher d'autres erreurs à l'avenir
        if self.async_mode not in ["threading", "gevent", "wsgi"]:
             # Si jamais l'environnement Docker injecte encore accidentellement "eventlet"
             if self.async_mode == "eventlet":
                 self.async_mode = "threading"

    # =========================================================
    # DEBUG
    # =========================================================
    def __repr__(self):

        return f"<SocketConfig async_mode={self.async_mode}>"