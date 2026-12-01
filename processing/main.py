"""Worker Y-Tioune (placeholder de reconstruction)."""
from __future__ import annotations

import logging
import time

from bootstrap.config.settings import Settings
from bootstrap.init_bootstrap.init import initialize

logger = logging.getLogger(__name__)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    initialize(Settings.from_env())
    logger.info("Worker Y-Tioune démarré (placeholder)")
    while True:
        time.sleep(60)


if __name__ == "__main__":
    main()
