"""Microservice de comptabilité dédié (readme_md.md §7).

Conteneur isolé qui expose la valorisation instantanée de l'entreprise :

    V_total = trésorerie + encours des prêts clients + valeur des stocks

Il peut aussi consommer les événements Redpanda (factures, prêts, ventes) pour
garder un journal temps réel. Lancement :

    python -m interface.comptabilite_service
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections import deque
from datetime import datetime

from flask import Flask, jsonify, request

from .application import services
from .infra.db import SessionLocal, init_db

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("y-tioune.comptabilite")

_evenements: deque = deque(maxlen=200)


def _consommer_evenements() -> None:
    """Consomme le topic métier en arrière-plan (best-effort)."""
    if os.getenv("KAFKA_ENABLED", "true").lower() != "true":
        return
    try:
        from confluent_kafka import Consumer, KafkaError
    except Exception:  # pragma: no cover
        logger.info("confluent_kafka absent : consommation désactivée")
        return

    consumer = Consumer({
        "bootstrap.servers": os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"),
        "group.id": os.getenv("KAFKA_COMPTA_GROUP", "y-tioune-comptabilite"),
        "auto.offset.reset": "latest",
        "socket.timeout.ms": 5000,
    })
    topic = os.getenv("KAFKA_EVENTS_TOPIC", "y-tioune.events")
    consumer.subscribe([topic])
    logger.info("Consommation des événements sur %s", topic)
    while True:
        message = consumer.poll(1.0)
        if message is None:
            continue
        if message.error():
            if message.error().code() != KafkaError._PARTITION_EOF:
                logger.warning("Erreur Kafka : %s", message.error())
            continue
        try:
            evenement = json.loads(message.value().decode("utf-8"))
            evenement["recu_le"] = datetime.utcnow().isoformat() + "Z"
            _evenements.appendleft(evenement)
        except Exception:  # pragma: no cover
            logger.warning("Événement illisible", exc_info=True)


def create_app() -> Flask:
    app = Flask(__name__)
    init_db(seed=False)

    if os.getenv("KAFKA_CONSUMER_ENABLED", "true").lower() == "true":
        thread = threading.Thread(target=_consommer_evenements, daemon=True)
        thread.start()

    @app.get("/health")
    def health():
        return jsonify({"status": "ok", "service": "y-tioune-comptabilite"})

    @app.get("/valorisation")
    def valorisation():
        session = SessionLocal()
        try:
            return jsonify(services.resume_comptabilite(session))
        finally:
            SessionLocal.remove()

    @app.get("/resume")
    def resume():
        session = SessionLocal()
        try:
            situation = services.situation_actif(session)
            comptes = services.resume_comptabilite(session)
            return jsonify({"situation": situation, "comptabilite": comptes})
        finally:
            SessionLocal.remove()

    @app.get("/evenements")
    def evenements():
        limite = int(request.args.get("limite", "50"))
        return jsonify({"evenements": list(_evenements)[:limite]})

    return app


app = create_app()

if __name__ == "__main__":
    port = int(os.getenv("COMPTA_PORT", "5010"))
    app.run(host="0.0.0.0", port=port)
