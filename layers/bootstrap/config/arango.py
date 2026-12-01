import os


class ArangoConfig:
    """
    Central configuration for ArangoDB.
    No side effects.
    """

    def __init__(self):


        # CONNECTION CONFIG

        self.host = os.getenv(
            "ARANGO_HOST",
            "http://arango:8529"
        )

        self.user = os.getenv("ARANGO_ROOT_USER")
        self.password = os.getenv("ARANGO_ROOT_PASSWORD")
        self.users = os.getenv("ARANGO_COLLECTION_USERS")


        # DATABASE CONFIG

        self.database = os.getenv(
            "ARANGO_DB",
            "db_dash_arango_pro"
        )


        # GRAPH CONFIG

        self.graph_name = os.getenv(
            "ARANGO_GRAPH_MAIN",
            "dash_graph"
        )


        # COLLECTION STATE

        self.collections = self._load_prefixed_env(
            prefix="ARANGO_COLLECTION_"
        )


        # EDGE COLLECTION STATE

        self.edge_collections = self._load_prefixed_env(
            prefix="ARANGO_EDGE_"
        )


        # VALIDATION

        self._validate()

    # LOAD ENV PREFIX
    def _load_prefixed_env(self, prefix):
        """
        Dynamically loads all env variables
        matching a prefix.
        """

        values = []

        for key, value in os.environ.items():

            if key.startswith(prefix):

                if value.strip():
                    values.append(value)

        return values

    # VALIDATION
    def _validate(self):

        if not self.host:
            raise ValueError("ARANGO_HOST is missing")

        if not self.user:
            raise ValueError("ARANGO_USER is missing")

        if not self.password:
            raise ValueError("ARANGO_PASSWORD is missing")

        if not self.database:
            raise ValueError("ARANGO_DB is missing")

        if not self.graph_name:
            raise ValueError("ARANGO_GRAPH_MAIN is missing")

        if not self.users:
            raise ValueError("ARANGO_COLLECTION_USERS is missing")

    # STATE ACCESS
    def get_all_document_collections(self):
        return self.collections

    def get_all_edge_collections(self):
        return self.edge_collections

    def get_all_collections(self):
        return (
            self.collections +
            self.edge_collections
        )

    def __repr__(self):

        return (
            f"<ArangoConfig "
            f"database={self.database} "
            f"graph={self.graph_name}>"
        )