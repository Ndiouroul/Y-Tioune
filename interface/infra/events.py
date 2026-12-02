"""Publication d'événements métier sur Redpanda (Kafka).

Best-effort : si le bus n'est pas joignable (tests, exécution locale sans
docker), la fonction retourne simplement ``False`` sans jamais bloquer le
traitement métier. Le microservice de comptabilité consomme ces événements.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any, Optional

logger = logging.getLogger("y-tioune.events")

_TOPIC = os.getenv("KAFKA_EVENTS_TOPIC", "y-tioune.events")
_producer = None


def _config() -> dict:
    return {
        "bootstrap.servers": os.getenv("KAFKA_BOOTSTRAP_SERVERS",
                                       "localhost:9092"),
        "client.id": os.getenv("KAFKA_CLIENT_ID", "y-tioune-app"),
        "message.timeout.ms": 3000,
        "socket.timeout.ms": 3000,
    }


def get_producer():
    global _producer
    if os.getenv("KAFKA_ENABLED", "true").lower() != "true":
        return None
    if _producer is None:
        try:
            from confluent_kafka import Producer
            _producer = Producer(_config())
        except Exception:  # pragma: no cover
            logger.debug("Producer Kafka indisponible", exc_info=True)
            _producer = None
    return _producer


def publier_evenement(type_evenement: str, payload: dict[str, Any],
                      topic: Optional[str] = None) -> bool:
    producer = get_producer()
    if producer is None:
        return False
    message = {
        "type": type_evenement,
        "payload": payload,
        "source": "y-tioune",
    }
    try:
        producer.produce(
            topic or _TOPIC,
            key=type_evenement.encode("utf-8"),
            value=json.dumps(message, ensure_ascii=False).encode("utf-8"),
        )
        producer.poll(0)
        return True
    except Exception:  # pragma: no cover
        logger.debug("Échec de publication Kafka", exc_info=True)
        return False
