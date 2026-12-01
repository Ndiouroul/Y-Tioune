from arango import ArangoClient
from config.arango import ArangoConfig


class ArangoFactory:
    """
    Factory responsible only for creating an ArangoDB client.

    No database creation.
    No collections.
    No graph logic.
    """

    @staticmethod
    def create_client(config: ArangoConfig):
        """
        Create and return an ArangoDB client instance.
        """

        client = ArangoClient(hosts=config.host)

        return client
