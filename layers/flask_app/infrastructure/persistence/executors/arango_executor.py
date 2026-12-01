from arango.exceptions import AQLQueryExecuteError


class ArangoExecutor:

    def fetch_all(self, query: str, params: dict = None, db = None) -> list:
        """
        Exécute une requête et retourne tous les documents sous forme de liste.
        """
        try:
            cursor = db.aql.execute(query, bind_vars=params or {})
            return [doc for doc in cursor]
        except AQLQueryExecuteError as e:
            print(f"❌ Erreur AQL (fetch_all) : {e}")
            raise

    def fetch_one(self, query: str, params: dict = None, db = None) -> dict | None:
        """
        Récupère un seul document de manière optimisée.
        """
        try:
            # On force le batch_size à 1 pour optimiser la mémoire et le réseau côté ArangoDB
            cursor = db.aql.execute(query, bind_vars=params or {}, batch_size=1)

            if cursor.empty():
                return None
            return cursor.next()

        except AQLQueryExecuteError as e:
            print(f"❌ Erreur AQL (fetch_one) : {e}")
            raise

    def fetch(self, query: str, params: dict = None, db = None) -> bool:
        """
        Utilisé pour les opérations d'écriture (INSERT, UPDATE, REMOVE, UPSERT).
        """
        try:
            db.aql.execute(query, bind_vars=params or {})
            return True
        except AQLQueryExecuteError as e:
            print(f"❌ Erreur AQL (execute) : {e}")
            return False