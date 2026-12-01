class PostgresExecutor:

    def fetch_one(self, query, params=None, conn=None):
        # Le 'with' garantit la fermeture automatique du curseur à la fin du bloc
        with conn.cursor() as cursor:
            cursor.execute(query, params)
            return cursor.fetchone()

    def fetch_all(self, query, params=None, conn=None):
        cursor = conn.cursor()

        cursor.execute(query, params or ())
        return cursor.fetchall()


    def fetch(self, query, params=None, conn=None):
        with conn.cursor() as cursor:
            cursor.execute(query, params or ())
            conn.commit()
            return True
