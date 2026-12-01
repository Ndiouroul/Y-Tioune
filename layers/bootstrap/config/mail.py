import os


class MailConfig:
    """
    SMTP Mail configuration (Gmail or any SMTP provider).
    """

    def __init__(self):

        # =========================
        # SMTP SERVER
        # =========================
        self.server = os.getenv("MAIL_SERVER", "smtp.gmail.com")
        self.port = int(os.getenv("MAIL_PORT", "587"))

        self.use_tls = os.getenv("MAIL_USE_TLS", "True") == "True"
        self.use_ssl = os.getenv("MAIL_USE_SSL", "False") == "True"

        # =========================
        # AUTH
        # =========================
        self.username = os.getenv("MAIL_USERNAME")
        self.password = os.getenv("MAIL_PASSWORD")

        # =========================
        # DEFAULT SENDER
        # =========================
        self.default_sender = os.getenv("MAIL_DEFAULT_SENDER")

        self._validate()

    # =========================================================
    # VALIDATION
    # =========================================================
    def _validate(self):

        if not self.server:
            raise ValueError("MAIL_SERVER is missing")

        if not self.port:
            raise ValueError("MAIL_PORT is missing")

        if not self.username:
            raise ValueError("MAIL_USERNAME is missing")

        if not self.password:
            raise ValueError("MAIL_PASSWORD is missing")

    # =========================================================
    # DEBUG
    # =========================================================
    def __repr__(self):

        return f"<MailConfig server={self.server} user={self.username}>"