class ArangoExecutor:
    def __init__(self):
        pass

    def fetch_all(self, query, params=None, db=None):
        try:
            cursor = db.aql.execute(query, bind_vars=params or {})
            return [doc for doc in cursor]
        except Exception as e:
            print(f"Error arango fetch_all: {e}")


    def fetch_one(self, query, params=None, db=None) -> dict:
        # On limite souvent à 1 pour être efficace
        cursor = db.aql.execute(query, bind_vars=params or {})
        try:
            return cursor.next() # Récupère le premier élément
        except Exception as e:
            print(f"Error arango fetch_one: {e}")

    def fetch(self, query, params=None, db=None):
        # Utilisé pour INSERT, UPDATE, DELETE (Data Manipulation)
        try:
            db.aql.execute(query, bind_vars=params or {})
            return True
        except Exception as e:
            print(f"Error arango fetch: {e}")












