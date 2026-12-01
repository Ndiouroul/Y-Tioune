import os


class PrometheusConfig:
    """
    Configuration object for Prometheus service.
    Responsible for:
    - loading environment variables
    - validating required fields
    - exposing normalized config values
    """

    def __init__(self):

        # =========================
        # NETWORK
        # =========================
        self.host = os.getenv("PROMETHEUS_HOST", "prometheus")
        self.port = int(os.getenv("PROMETHEUS_PORT", "9090"))

        # =========================
        # SCRAPING
        # =========================
        self.scrape_interval = os.getenv(
            "PROMETHEUS_SCRAPE_INTERVAL",
            "15s"
        )

        self.evaluation_interval = os.getenv(
            "PROMETHEUS_EVALUATION_INTERVAL",
            "15s"
        )

        # =========================
        # STORAGE
        # =========================
        self.data_path = os.getenv(
            "PROMETHEUS_DATA_PATH",
            "/prometheus"
        )

        # =========================
        # ALERTING
        # =========================
        self.alertmanager_host = os.getenv(
            "PROMETHEUS_ALERTMANAGER_HOST",
            "alertmanager"
        )

        self.alertmanager_port = int(
            os.getenv("PROMETHEUS_ALERTMANAGER_PORT", "9093")
        )

        # =========================
        # DASH SERVICES TARGETS
        # =========================
        self.targets = {
            "flask_api": os.getenv(
                "PROMETHEUS_TARGET_FLASK",
                "flask:5000"
            ),

            "airflow": os.getenv(
                "PROMETHEUS_TARGET_AIRFLOW",
                "airflow-webserver:8080"
            ),

            "redpanda": os.getenv(
                "PROMETHEUS_TARGET_REDPANDA",
                "redpanda:9644"
            ),

            "postgres": os.getenv(
                "PROMETHEUS_TARGET_POSTGRES",
                "postgres:9187"
            ),

            "node_exporter": os.getenv(
                "PROMETHEUS_TARGET_NODE_EXPORTER",
                "node-exporter:9100"
            ),
        }

        self._validate()

    # =========================
    # VALIDATION
    # =========================
    def _validate(self):

        if not self.host:
            raise ValueError("PROMETHEUS_HOST missing")

        if not self.port:
            raise ValueError("PROMETHEUS_PORT missing")

        if not isinstance(self.targets, dict):
            raise ValueError("PROMETHEUS_TARGETS invalid")

    # =========================
    # URL HELPERS
    # =========================
    def base_url(self):

        return f"http://{self.host}:{self.port}"

    def alertmanager_url(self):

        return (
            f"http://{self.alertmanager_host}:"
            f"{self.alertmanager_port}"
        )