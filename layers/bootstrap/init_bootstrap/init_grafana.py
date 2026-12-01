import time
import requests

from config.grafana import GrafanaConfig
from factory.factory_grafana import GrafanaFactory


class GrafanaInitializer:
    """
    Bootstrap initializer for Grafana.
    """

    def __init__(self):

        self.config = GrafanaConfig()

        self.session = GrafanaFactory.create_session(self.config)

        self.health_url = GrafanaFactory.create_health_url(self.config)
        self.datasource_url = GrafanaFactory.create_datasource_url(self.config)
        self.dashboard_url = GrafanaFactory.create_dashboard_url(self.config)

    # =========================
    # WAIT READY
    # =========================
    def wait_until_ready(self, retries=30, delay=2):

        print("⏳ Waiting for Grafana...")

        for _ in range(retries):

            try:
                r = self.session.get(self.health_url, timeout=5)

                if r.status_code == 200:
                    print("✅ Grafana ready")
                    return True

            except requests.RequestException:
                pass

            time.sleep(delay)

        raise RuntimeError("❌ Grafana not reachable")

    # =========================
    # CHECK HEALTH
    # =========================
    def check_health(self):

        print("🩺 Checking Grafana health...")

        r = self.session.get(self.health_url, timeout=5)

        if r.status_code != 200:
            raise RuntimeError("❌ Grafana unhealthy")

        print("✅ Grafana healthy")

    # =========================
    # CREATE PROMETHEUS DATASOURCE
    # =========================
    def ensure_prometheus_datasource(self):

        print("🔌 Ensuring Prometheus datasource...")

        payload = {
            "name": "Prometheus",
            "type": "prometheus",
            "access": "proxy",
            "url": self.config.prometheus_url,
            "isDefault": True
        }

        r = self.session.post(
            self.datasource_url,
            json=payload,
            timeout=5
        )

        # 409 = already exists
        if r.status_code not in (200, 409):
            raise RuntimeError(
                f"❌ Datasource error: {r.text}"
            )

        print("✅ Prometheus datasource ready")

    # =========================
    # MAIN
    # =========================
    def run(self):

        try:

            print("🚀 Starting Grafana initialization...")

            self.wait_until_ready()

            self.check_health()

            self.ensure_prometheus_datasource()

            print("✅ Grafana initialized successfully")

        except Exception as e:

            print("❌ Grafana initialization failed")
            raise e