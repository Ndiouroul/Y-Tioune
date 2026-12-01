from psycopg2.extras import RealDictCursor


class PostgresExecutor:

    def fetch_one(self, query, params=None, conn=None)->dict | bool:
        # Le 'with' garantit la fermeture automatique du curseur à la fin du bloc
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(query, params)
                return cursor.fetchone()
        except Exception as e:
            print(f"Erreur fetch_one ingestion postgres: {e}")
            return False

    def fetch_all(self, query, params=None, conn=None) -> dict | bool:
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(query, params or ())
                return cursor.fetchall()
        except Exception as e:
            print(f"Erreur lecture fetch_all ingestion postgres : {e}")
            return False


    def fetch(self, query, params=None, conn=None)-> bool:
        try:
            with conn.cursor() as cursor:
                cursor.execute(query, params or ())
                conn.commit()
                return True
        except Exception as e:
            print(f"Erreur fetch ingestion postgres : {e}")
            return False
