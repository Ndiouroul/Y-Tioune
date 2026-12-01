from config.prometheus import PrometheusConfig
from factory.factory_prometheus import PrometheusFactory

import requests
import time


class PrometheusInitializer:
    """
    Bootstrap initializer for Prometheus.

    Responsibilities:
    - wait for Prometheus readiness
    - validate API access
    - validate scrape targets
    - reload Prometheus config if needed
    """

    def __init__(self):

        self.config = PrometheusConfig()

        self.session = PrometheusFactory.create_session()

        self.health_url = (
            PrometheusFactory.create_healthcheck_url(
                self.config
            )
        )

        self.ready_url = (
            PrometheusFactory.create_readycheck_url(
                self.config
            )
        )

        self.targets_url = (
            PrometheusFactory.create_targets_url(
                self.config
            )
        )

        self.reload_url = (
            PrometheusFactory.create_reload_url(
                self.config
            )
        )

        self.rules_url = (
            PrometheusFactory.create_rules_url(
                self.config
            )
        )

    # =========================================
    # WAIT FOR PROMETHEUS
    # =========================================
    def wait_until_ready(
        self,
        retries=30,
        delay=2
    ):

        print("⏳ Waiting for Prometheus...")

        for attempt in range(retries):

            try:

                response = self.session.get(
                    self.ready_url,
                    timeout=5
                )

                if response.status_code == 200:

                    print("✅ Prometheus is ready")
                    return True

            except requests.RequestException:
                pass

            time.sleep(delay)

        raise RuntimeError(
            "❌ Prometheus not reachable"
        )

    # =========================================
    # HEALTHCHECK
    # =========================================
    def check_health(self):

        print("🩺 Checking Prometheus health...")

        response = self.session.get(
            self.health_url,
            timeout=5
        )

        if response.status_code != 200:

            raise RuntimeError(
                "❌ Prometheus unhealthy"
            )

        print("✅ Prometheus healthy")

    # =========================================
    # CHECK SCRAPE TARGETS
    # =========================================
    def check_targets(self):

        print("🎯 Checking scrape targets...")

        response = self.session.get(
            self.targets_url,
            timeout=5
        )

        response.raise_for_status()

        data = response.json()

        active_targets = (
            data.get("data", {})
            .get("activeTargets", [])
        )

        print(
            f"📡 Active targets: "
            f"{len(active_targets)}"
        )

        for target in active_targets:

            labels = target.get("labels", {})
            health = target.get("health")

            print(
                f" - {labels.get('job')} "
                f"=> {health}"
            )

    # =========================================
    # CHECK RULES
    # =========================================
    def check_rules(self):

        print("📏 Checking rules...")

        response = self.session.get(
            self.rules_url,
            timeout=5
        )

        response.raise_for_status()

        data = response.json()

        groups = (
            data.get("data", {})
            .get("groups", [])
        )

        print(
            f"📚 Rule groups loaded: "
            f"{len(groups)}"
        )

    # =========================================
    # RELOAD CONFIG
    # =========================================
    def reload_config(self):

        print("🔄 Reloading Prometheus config...")

        response = self.session.post(
            self.reload_url,
            timeout=5
        )

        if response.status_code != 200:

            raise RuntimeError(
                "❌ Failed to reload config"
            )

        print("✅ Prometheus config reloaded")

    # =========================================
    # MAIN RUN
    # =========================================
    def run(self):

        try:

            print(
                "🚀 Starting Prometheus initialization..."
            )

            self.wait_until_ready()

            self.check_health()

            self.check_targets()

            self.check_rules()

            print(
                "✅ Prometheus initialized successfully"
            )

        except Exception as e:

            print(
                "❌ Prometheus initialization failed"
            )

            raise e