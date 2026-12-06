"""Configuration centrale de Y-Thioune (variables d'environnement)."""
import os


def _bool(name, default=False):
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _dsn(value):
    if value and value.startswith(("postgres://", "postgresql://", "postgresql+psycopg2://")):
        return "postgresql+psycopg://" + value.split("://", 1)[1]
    return value


class Config:
    def __init__(self, **overrides):
        base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        self.ENV = os.getenv("APP_ENV", "development")
        self.SECRET_KEY = os.getenv("SECRET_KEY") or "dev-only-change-me"
        self.STORAGE_PATH = os.getenv("STORAGE_PATH") or os.path.join(base_dir, "storage")
        dsn = _dsn(os.getenv("POSTGRES_DSN") or os.getenv("DATABASE_URL"))
        self.DATABASE_URL = dsn or "sqlite:///" + os.path.join(self.STORAGE_PATH, "ytioune.sqlite3")
        # Comptabilité : service indépendant, base dédiée possible (sinon même serveur, tables acc_*).
        self.ACCOUNTING_DATABASE_URL = _dsn(os.getenv("ACCOUNTING_DATABASE_URL")) or self.DATABASE_URL
        self.ACCOUNTING_URL = (os.getenv("ACCOUNTING_URL") or "").rstrip("/")  # API du service comptable
        self.ACCOUNTING_API_TOKEN = os.getenv("ACCOUNTING_API_TOKEN", "")
        self.ACCOUNTING_SIGNING_KEY = os.getenv("ACCOUNTING_SIGNING_KEY", "")
        self.DB_ECHO = _bool("POSTGRES_ECHO")
        self.AUTO_MIGRATE = _bool("AUTO_MIGRATE", True)

        self.PUBLIC_BASE_URL = (os.getenv("PUBLIC_BASE_URL") or "").rstrip("/")
        self.TIMEZONE = os.getenv("APP_TIMEZONE", "Africa/Dakar")

        self.REDIS_URL = os.getenv("REDIS_URL", "")
        # readme_cons §24 : versions minimales des clients ; §33 : langues proposées.
        self.MIN_CLIENT_VERSIONS = os.getenv("MIN_CLIENT_VERSIONS", "")
        self.LANGUAGES = os.getenv("LANGUAGES", "fr,en")
        self.KAFKA_BROKERS = os.getenv("KAFKA_BROKERS", "")
        self.KAFKA_TOPIC = os.getenv("KAFKA_TOPIC", "ytioune.events")

        self.MAIL_SERVER = os.getenv("MAIL_SERVER", "")
        self.MAIL_PORT = int(os.getenv("MAIL_PORT", "587") or 587)
        self.MAIL_USERNAME = os.getenv("MAIL_USERNAME", "")
        self.MAIL_PASSWORD = os.getenv("MAIL_PASSWORD", "")
        self.MAIL_DEFAULT_SENDER = os.getenv("MAIL_DEFAULT_SENDER", "") or self.MAIL_USERNAME
        self.MAIL_USE_TLS = _bool("MAIL_USE_TLS", True)
        self.MAIL_USE_SSL = _bool("MAIL_USE_SSL", False)

        self.SMS_GATEWAY_URL = os.getenv("SMS_GATEWAY_URL", "")
        self.SMS_GATEWAY_TOKEN = os.getenv("SMS_GATEWAY_TOKEN", "")

        # Paiements mobiles : confirmation serveur à serveur si un secret webhook est configuré,
        # sinon référence de transaction + vérification par un responsable habilité (§10.2).
        self.WAVE_WEBHOOK_SECRET = os.getenv("WAVE_WEBHOOK_SECRET", "")
        self.ORANGE_MONEY_WEBHOOK_SECRET = os.getenv("ORANGE_MONEY_WEBHOOK_SECRET", "")

        # Workshop Cloud (allocation GPU) et jeton des appels serveur à serveur
        self.WORKSHOP_URL = (os.getenv("WORKSHOP_URL") or "").rstrip("/")
        self.SERVICE_TOKEN = os.getenv("YTIOUNE_SERVICE_TOKEN", "")

        # Politique (README §30 : valeurs configurables, pas d'hypothèse cachée dans le code)
        self.STOCK_VALUATION = os.getenv("STOCK_VALUATION", "weighted_average")
        self.ACTIVATION_TTL_HOURS = int(os.getenv("ACTIVATION_TTL_HOURS", "72"))
        self.TRUSTED_PROXY_COUNT = int(os.getenv("TRUSTED_PROXY_COUNT", "0") or 0)

        self.OWNER_EMAIL = os.getenv("DASH_EMAIL", "")
        self.OWNER_PSEUDO = os.getenv("DASH_USER", "")
        self.OWNER_PASSWORD = os.getenv("DASH_PWD", "")
        self.OWNER_NAME = os.getenv("DASH_NOM", "")
        self.OWNER_PHONE = os.getenv("DASH_PHONE", "")

        self.SEED_DEMO = _bool("SEED_DEMO", False)
        self.TESTING = False
        self.MAX_CONTENT_LENGTH = 16 * 1024 * 1024
        self.SESSION_COOKIE_HTTPONLY = True
        self.SESSION_COOKIE_SAMESITE = "Lax"
        self.SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", self.ENV == "production")
        self.WTF_CSRF_TIME_LIMIT = None

        for key, value in overrides.items():
            setattr(self, key, value)

    def as_dict(self):
        return {k: v for k, v in self.__dict__.items() if k.isupper()}


def check_production(config):
    """Refuse de démarrer en production avec une configuration dangereuse."""
    if config.get("ENV") != "production":
        return
    problems = []
    key = config.get("SECRET_KEY") or ""
    if key == "dev-only-change-me" or len(key) < 32:
        problems.append("SECRET_KEY doit contenir au moins 32 caractères aléatoires")
    if config.get("SEED_DEMO"):
        problems.append("SEED_DEMO doit être désactivé")
    if config.get("OWNER_PASSWORD") and len(config["OWNER_PASSWORD"]) < 12:
        problems.append("DASH_PWD doit contenir au moins 12 caractères")
    if config.get("ACCOUNTING_URL") and len(config.get("ACCOUNTING_API_TOKEN") or "") < 32:
        problems.append("ACCOUNTING_API_TOKEN doit contenir au moins 32 caractères")
    if not config.get("ACCOUNTING_URL"):
        problems.append("ACCOUNTING_URL est obligatoire (service comptable indépendant)")
    for name in ("WAVE_WEBHOOK_SECRET", "ORANGE_MONEY_WEBHOOK_SECRET", "SERVICE_TOKEN"):
        if config.get(name) and len(config[name]) < 32:
            problems.append(f"{name} doit contenir au moins 32 caractères")
    if config.get("DATABASE_URL", "").startswith("sqlite"):
        problems.append("PostgreSQL est obligatoire en production")
    if problems:
        raise RuntimeError("Configuration de production refusée : " + " ; ".join(problems) + ".")
