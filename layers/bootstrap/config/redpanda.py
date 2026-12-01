import os


class RedpandaConfig:
    """
    Configuration for Redpanda (Kafka-compatible broker).
    """

    def __init__(self):

        # =========================
        # BROKER CONNECTION
        # =========================
        self.bootstrap_servers = os.getenv(
            "KAFKA_BOOTSTRAP_SERVERS",
            "redpanda:9092"
        )

        self._validate()

    # =========================================================
    # VALIDATION
    # =========================================================
    def _validate(self):

        if not self.bootstrap_servers:
            raise ValueError("KAFKA_BOOTSTRAP_SERVERS is missing")

    # =========================================================
    # DEBUG
    # =========================================================
    def __repr__(self):

        return f"<RedpandaConfig bootstrap={self.bootstrap_servers}>"