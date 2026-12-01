import os


class SocketConfig:
    """
    Configuration for real-time Socket.IO system.
    """

    def __init__(self):

        # =========================
        # SOCKET SERVER SETTINGS
        # =========================
        self.async_mode = os.getenv("SOCKET_ASYNC_MODE", "eventlet")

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

    # =========================================================
    # DEBUG
    # =========================================================
    def __repr__(self):

        return f"<SocketConfig async_mode={self.async_mode}>"