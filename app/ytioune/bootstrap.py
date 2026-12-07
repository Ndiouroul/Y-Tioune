"""Service d'initialisation (§18) : vérifie les dépendances, crée schémas, rôle de lecture et topics, puis s'arrête.

Exécuté une fois par `docker compose up` (conteneur bootstrap, restart: "no").
Idempotent : peut être relancé sans effet de bord.
"""
import logging
import os
import re
import sys
import time

from sqlalchemy import text

log = logging.getLogger("ytioune.bootstrap")
READER_ROLE = "ytioune_outbox_reader"


def _wait(name, check, timeout=120):
    deadline = time.time() + timeout
    while True:
        try:
            check()
            log.info("%s : disponible", name)
            return True
        except Exception as exc:  # noqa: BLE001 - on réessaie jusqu'au délai
            if time.time() > deadline:
                log.error("%s : indisponible (%s)", name, type(exc).__name__)
                return False
            time.sleep(2)


def _operations():
    """Schéma opérationnel, référentiels et compte de direction (sous verrou consultatif)."""
    from . import create_app
    app = create_app(AUTO_MIGRATE=True)
    return app


def _outbox_reader(app):
    """Rôle PostgreSQL en lecture seule sur l'outbox, utilisé par le service comptable."""
    password = os.getenv("OUTBOX_READER_PASSWORD") or ""
    from .db import get_engine, is_postgres
    with app.app_context():
        engine = get_engine()
        if not is_postgres() or not password:
            log.info("Rôle de lecture de l'outbox : ignoré (SQLite ou OUTBOX_READER_PASSWORD absent)")
            return
        dbname = engine.url.database
        if not re.fullmatch(r"[A-Za-z0-9_]+", dbname or ""):
            raise SystemExit("Nom de base PostgreSQL inattendu.")
        with engine.begin() as conn:
            exists = conn.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": READER_ROLE}).scalar()
            # Identifiant (%I) et mot de passe (%L) échappés par PostgreSQL lui-même : aucune concaténation.
            template = ("ALTER ROLE %I LOGIN PASSWORD %L" if exists
                        else "CREATE ROLE %I LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE")
            stmt = conn.execute(text("SELECT format(CAST(:t AS text), CAST(:r AS text), CAST(:p AS text))"),
                                {"t": template, "r": READER_ROLE, "p": password}).scalar()
            conn.execute(text(stmt))
            conn.execute(text(f'REVOKE ALL ON ALL TABLES IN SCHEMA public FROM "{READER_ROLE}"'))
            conn.execute(text(f'GRANT CONNECT ON DATABASE "{dbname}" TO "{READER_ROLE}"'))
            conn.execute(text(f'GRANT USAGE ON SCHEMA public TO "{READER_ROLE}"'))
            conn.execute(text(f'GRANT SELECT ON outbox_events TO "{READER_ROLE}"'))
        log.info("Rôle %s : SELECT sur outbox_events uniquement", READER_ROLE)


def _accounting():
    from .accounting.app import configure_from_env
    from .accounting.db import create_all
    configure_from_env()
    create_all()
    log.info("Schéma comptable : prêt")


def _redis():
    url = os.getenv("REDIS_URL")
    if not url:
        return True
    import redis
    return _wait("Redis", lambda: redis.Redis.from_url(url, socket_timeout=3).ping())


def _kafka():
    brokers = os.getenv("KAFKA_BROKERS")
    if not brokers:
        return True
    from confluent_kafka.admin import AdminClient, NewTopic
    admin = AdminClient({"bootstrap.servers": brokers})
    if not _wait("Redpanda", lambda: admin.list_topics(timeout=5)):
        return False
    topic = os.getenv("KAFKA_TOPIC", "ytioune.events")
    if topic not in admin.list_topics(timeout=5).topics:
        for _, fut in admin.create_topics([NewTopic(topic, num_partitions=3, replication_factor=1)]).items():
            fut.result()
        log.info("Topic %s : créé", topic)
    return True


def _seaweed():
    if os.getenv("STORAGE_BACKEND", "local") != "s3":
        return True
    from .services.storage import _bucket, _s3
    client = _s3()
    if not _wait("SeaweedFS", client.list_buckets):
        return False
    names = {b["Name"] for b in client.list_buckets().get("Buckets", [])}
    if _bucket() not in names:
        client.create_bucket(Bucket=_bucket())
        log.info("Bucket %s : créé", _bucket())
    # Reprise des fichiers de l'ancien stockage local (idempotente, originaux conservés).
    from .socle import datastack
    datastack.migrate_local_files(os.path.join(os.getenv("STORAGE_PATH", "/app/storage"), "uploads"),
                                  client, _bucket())
    return True


def _arango(app):
    from .socle import datastack
    with app.app_context():
        return datastack.wait_arango()


def main():
    from .socle import observability
    observability.configure_logging("y-tioune-bootstrap")
    strict = os.getenv("BOOTSTRAP_STRICT", "true").lower() in ("1", "true", "yes")
    app = _operations()
    log.info("Schéma opérationnel : prêt")
    _outbox_reader(app)
    _accounting()
    optional = {"Redis": _redis(), "Redpanda": _kafka(), "SeaweedFS": _seaweed(), "ArangoDB": _arango(app)}
    failed = [name for name, ok in optional.items() if not ok]
    if failed and strict:
        log.error("Dépendances indisponibles : %s", ", ".join(failed))
        sys.exit(1)
    log.info("Initialisation terminée.")


if __name__ == "__main__":
    main()
