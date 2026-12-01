import requests


class GrafanaFactory:
    """
    Factory for Grafana HTTP API client.
    """

    @staticmethod
    def create_session(config):

        session = requests.Session()

        session.auth = (
            config.admin_user,
            config.admin_password
        )

        session.headers.update({
            "Content-Type": "application/json",
            "Accept": "application/json"
        })

        return session

    @staticmethod
    def create_health_url(config):

        return f"{config.base_url()}/api/health"

    @staticmethod
    def create_datasource_url(config):

        return f"{config.api_url()}/datasources"

    @staticmethod
    def create_dashboard_url(config):

        return f"{config.api_url()}/dashboards/db"

    @staticmethod
    def create_search_url(config):

        return f"{config.api_url()}/search"