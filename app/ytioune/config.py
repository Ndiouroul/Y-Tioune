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
        # Serveur GPU Cons (readme_cons §11) : validations par l'IA et assistant conversationnel.
        self.YGPU_ENABLED = _bool("YGPU_ENABLED", False)
        self.YGPU_BASE_URL = (os.getenv("YGPU_BASE_URL") or "").rstrip("/")
        self.YGPU_API_KEY = os.getenv("YGPU_API_KEY", "")
        self.YGPU_CALLBACK_SECRET = os.getenv("YGPU_CALLBACK_SECRET", "")
        self.YGPU_MEDIA_BASE_URL = (os.getenv("YGPU_MEDIA_BASE_URL") or "").rstrip("/")
        self.YGPU_VALIDATION_TIMEOUT = float(os.getenv("YGPU_VALIDATION_TIMEOUT", "30") or 30)
        self.YGPU_CONVERSATION_TIMEOUT = float(os.getenv("YGPU_CONVERSATION_TIMEOUT", "60") or 60)
        self.YGPU_USER_AGENT = "Y-Thioune/1"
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
        # Vérification du téléphone : WhatsApp Business (Cloud API, socle/whatsapp), puis SMS, puis email (repli).
        self.WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN", "")
        self.WHATSAPP_PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
        self.WHATSAPP_OTP_TEMPLATE = os.getenv("WHATSAPP_OTP_TEMPLATE", "code_verification")
        self.WHATSAPP_TEMPLATE_LANG = os.getenv("WHATSAPP_TEMPLATE_LANG", "fr")
        self.WHATSAPP_OTP_BUTTON = os.getenv("WHATSAPP_OTP_BUTTON", "true")
        self.WHATSAPP_API_VERSION = os.getenv("WHATSAPP_API_VERSION", "v23.0")
        self.WHATSAPP_DEFAULT_COUNTRY = os.getenv("WHATSAPP_DEFAULT_COUNTRY", "221")
        self.PHONE_OTP_EMAIL_FALLBACK = _bool("PHONE_OTP_EMAIL_FALLBACK", True)

        # Paiements mobiles : confirmation serveur à serveur si un secret webhook est configuré,
        # sinon référence de transaction + vérification par un responsable habilité (§10.2).
        self.WAVE_WEBHOOK_SECRET = os.getenv("WAVE_WEBHOOK_SECRET", "")
        self.ORANGE_MONEY_WEBHOOK_SECRET = os.getenv("ORANGE_MONEY_WEBHOOK_SECRET", "")

        # Jeton des appels serveur à serveur (métriques). La gestion des GPU relève entièrement de Y-GPU.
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
