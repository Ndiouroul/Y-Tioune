import os


class GrafanaConfig:
    """
    Configuration for Grafana service.
    """

    def __init__(self):

        # =========================
        # SERVER
        # =========================
        self.host = os.getenv("GRAFANA_HOST", "grafana")
        self.port = int(os.getenv("GRAFANA_PORT", "3000"))

        # =========================
        # AUTH
        # =========================
        self.admin_user = os.getenv("GRAFANA_ADMIN_USER", "admin")
        self.admin_password = os.getenv("GRAFANA_ADMIN_PASSWORD", "admin")

        # =========================
        # PROVISIONING
        # =========================
        self.datasources_path = os.getenv(
            "GRAFANA_DATASOURCES_PATH",
            "/etc/grafana/provisioning/datasources"
        )

        self.dashboards_path = os.getenv(
            "GRAFANA_DASHBOARDS_PATH",
            "/etc/grafana/provisioning/dashboards"
        )

        # =========================
        # DASH SYSTEM SOURCES
        # =========================
        self.prometheus_url = os.getenv(
            "GRAFANA_PROMETHEUS_URL",
            "http://prometheus:9090"
        )

        self._validate()

    def _validate(self):

        if not self.host:
            raise ValueError("GRAFANA_HOST missing")

        if not self.admin_user:
            raise ValueError("GRAFANA_ADMIN_USER missing")

        if not self.admin_password:
            raise ValueError("GRAFANA_ADMIN_PASSWORD missing")

    def base_url(self):

        return f"http://{self.host}:{self.port}"

    def api_url(self):

        return f"{self.base_url()}/api"