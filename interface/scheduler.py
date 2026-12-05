"""Mise à jour planifiée de l'état du système (prêts, retards, paliers).

Ce module tourne comme service autonome (conteneur scheduler/processing métier) :

    python -m interface.scheduler

Il parcourt régulièrement les prêts/comptes concernés et applique les règles :
- rétrogradation hebdomadaire / blocage (délais)
- mise à jour du statut des prêts
- synchronisation de l'état des comptes clients (palier, blocage, compteur RDS)
"""

from __future__ import annotations

import logging
import os
import time

from .application.services import mettre_a_jour_etat_systeme, traiter_outbox
from .infra.db import SessionLocal, init_db

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("y-tioune.scheduler")


def executer_une_fois() -> dict:
    session = SessionLocal()
    try:
        bilan = mettre_a_jour_etat_systeme(session)
        publies = traiter_outbox(session)
        bilan["outbox"] = publies
        logger.info(
            "Mise à jour système : %s prêt(s) examiné(s), %s rétrogradation(s), %s blocage(s)",
            bilan.get("traites", 0), bilan.get("retrogrades", 0), bilan.get("bloques", 0),
        )
        logger.info(
            "Outbox : %s publié(s), %s échec(s), %s restant(s)",
            publies.get("publies", 0), publies.get("echecs", 0),
            publies.get("restants", 0),
        )
        return bilan
    finally:
        SessionLocal.remove()


def main() -> None:
    init_db()
    intervalle = int(os.getenv("RETARDS_INTERVAL_SECONDS", "86400"))
    logger.info("Démarrage de la mise à jour planifiée du système (intervalle %ss)", intervalle)
    while True:
        try:
            executer_une_fois()
        except Exception:  # pragma: no cover - on ne tue pas le service
            logger.exception("Échec de la mise à jour planifiée du système")
        time.sleep(intervalle)


if __name__ == "__main__":
    main()
