from arango.exceptions import DatabaseCreateError, CollectionCreateError
from config.arango import ArangoConfig
from factory.factory_arango import ArangoFactory


class ArangoInitializer:
    """
    Initializes ArangoDB infrastructure:
    - database
    - collections
    - edge collections
    - graph
    """

    def __init__(self):
        self.config = ArangoConfig()

        self.client = ArangoFactory.create_client(self.config)

        self.sys_db = self.client.db(
            "_system",
            username=self.config.user,
            password=self.config.password
        )

        self.db = None

    # DATABASE
    def ensure_database(self):
        """
        Create database if it does not exist.
        """

        if not self.sys_db.has_database(self.config.database):

            self.sys_db.create_database(self.config.database)
            print(f"📦 Database created: {self.config.database}")

        else:
            print(f"📦 Database exists: {self.config.database}")

        self.db = self.client.db(
            self.config.database,
            username=self.config.user,
            password=self.config.password
        )

        # COLLECTIONS
    def ensure_collections(self):
        """
        Create document + edge collections if missing, with zone_id sharding.
        """
        # 1. Gestion des collections de Documents
        for col in self.config.get_all_document_collections():
            if not self.db.has_collection(col):
                creation_kwargs = {}
                if col == "localities":
                    print(f"⚙️ Configured sharding by 'zone_id' for Document collection: {col}")
                    # CORRECTION : On utilise shard_fields au lieu de shard_keys
                    creation_kwargs["shard_fields"] = ["zone_id"]
                self.db.create_collection(col, **creation_kwargs)
                print(f"📦 Collection created: {col}")
            else:
                print(f"📦 Collection exists: {col}")
        # 2. Gestion des collections d'Arêtes (Edges)
        for edge in self.config.get_all_edge_collections():
            if not self.db.has_collection(edge):
                creation_kwargs = {}
                # ATTENTION : En ArangoDB Community, on ne sharde PAS manuellement
                # les edges par une clé custom. Ils suivent le mécanisme _from / _to.
                if edge == "localities_edges":
                    print(f"ℹ️ Edge collection '{edge}' will rely on default graph sharding.")
                # Attention à bien passer edge=True pour spécifier le type à ArangoDB
                self.db.create_collection(edge, edge=True, **creation_kwargs)
                print(f"🔗 Edge collection created: {edge}")
            else:
                print(f"🔗 Edge collection exists: {edge}")

    # GRAPH
    def ensure_graph(self):
        """
        Create graph if it does not exist.
        """

        if self.db.has_graph(self.config.graph_name):
            # print(f"📊 Graph exists: {self.config.graph_name}")
            return

        edge_definitions = [
            {
                "edge_collection": edge,
                "from_vertex_collections": self.config.collections,
                "to_vertex_collections": self.config.collections,
            }
            for edge in self.config.edge_collections
        ]

        self.db.create_graph(
            name=self.config.graph_name,
            edge_definitions=edge_definitions
        )

        print(f"📊 Graph created: {self.config.graph_name}")

    # RUN
    def run(self):
        """
        Full initialization pipeline.
        """

        print("🚀 Starting Arango initialization...")

        self.ensure_database()
        self.ensure_collections()
        self.ensure_graph()

        print("✅ Arango initialization completed")