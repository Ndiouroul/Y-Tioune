import requests


class PrometheusFactory:
    """
    Factory responsible for creating
    Prometheus clients and helpers.
    """

    @staticmethod
    def create_session():

        session = requests.Session()

        session.headers.update({
            "Content-Type": "application/json"
        })

        return session

    @staticmethod
    def create_healthcheck_url(config):

        return (
            f"{config.base_url()}/-/healthy"
        )

    @staticmethod
    def create_readycheck_url(config):

        return (
            f"{config.base_url()}/-/ready"
        )

    @staticmethod
    def create_reload_url(config):

        return (
            f"{config.base_url()}/-/reload"
        )

    @staticmethod
    def create_targets_url(config):

        return (
            f"{config.base_url()}/api/v1/targets"
        )

    @staticmethod
    def create_query_url(config):

        return (
            f"{config.base_url()}/api/v1/query"
        )

    @staticmethod
    def create_rules_url(config):

        return (
            f"{config.base_url()}/api/v1/rules"
        )