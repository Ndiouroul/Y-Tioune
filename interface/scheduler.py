"""Traitement planifié des retards (README §6.9).

Ce module peut tourner comme service autonome :

    python -m interface.scheduler

Il parcourt régulièrement les prêts impayés et applique les règles du domaine
(rétrogradation hebdomadaire, blocage au palier -1).
"""

from __future__ import annotations

import logging
import os
import time

from .application.services import traiter_retards
from .infra.db import SessionLocal, init_db

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("y-tioune.scheduler")


def executer_une_fois() -> dict:
    session = SessionLocal()
    try:
        bilan = traiter_retards(session)
        logger.info(
            "Retards : %s prêt(s) examiné(s), %s rétrogradation(s), %s blocage(s)",
            bilan["traites"], bilan["retrogrades"], bilan["bloques"],
        )
        return bilan
    finally:
        SessionLocal.remove()


def main() -> None:
    init_db()
    intervalle = int(os.getenv("RETARDS_INTERVAL_SECONDS", "86400"))
    logger.info("Démarrage du traitement des retards (intervalle %ss)", intervalle)
    while True:
        try:
            executer_une_fois()
        except Exception:  # pragma: no cover - on ne tue pas le service
            logger.exception("Échec du traitement des retards")
        time.sleep(intervalle)


if __name__ == "__main__":
    main()
