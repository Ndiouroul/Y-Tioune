from domaine.ports.postgres_port import PortLogin
from domaine.ports.postgres_port import PortPotsgresSignup
from domaine.ports.postgres_port import PortIngestion
from exceptions.exceptions import DomainException


class AdapterPostgresIngestion(PortIngestion):
    def __init__(self, conn, executor):
        self.conn = conn
        self.executor =executor

    def save_ingestion_postgres_magnet(self, magnet):
        query = """
            INSERT INTO ingestion_magnet (magnet)
                VALUES(%s)
                """
        params=(magnet)

        return self.executor.fetch(query, params, self.conn)

    def save_ingestion_postgres_url(self, url, name):
        query = """
            INSERT INTO ingestion_url (url, name)
                VALUES(%s, %s)
                """
        params=(url, name)

        return self.executor.fetch(query, params, self.conn)

    def save_ingestion_postgres_file(self, name, type_data, download):
        query = """
            INSERT INTO ingestion_flask_file (name_seaweed, type_data, download)
                VALUES(%s, %s, %s)
                """
        params=(name, type_data, download)

        return self.executor.fetch(query, params, self.conn)

    def save_ingestion_postgres_torrent(self, torrent):
        query = """ INSERT INTO ingestion_torrent_url(url, source_data, type_data)
                    VALUES(%s, %s, %s) """

        params = (torrent['url'], torrent['source'], torrent['type'])

        return self.executor.fetch(query, params, self.conn)

    def check_exists_torrent(self, torrent):
        query = """SELECT * FROM ingestion_torrent_url WHERE url = %s """

        params = (torrent,)

        return self.executor.fetch_one(query, params, self.conn)

    def check_exists_magnet(self, magnet):
        query = """SELECT * FROM ingestion_magnet WHERE url = %s """

        params = (magnet,)

        return self.executor.fetch_one(query, params, self.conn)

class AdapterLogin(PortLogin):
    def __init__(self, conn, executor):
        self.conn = conn
        self.executor = executor

    def login(self, pseudo):
        query = " SELECT * FROM users WHERE pseudo = %s "

        params = (pseudo,)

        try:
            res = self.executor.fetch_one(query, params, self.conn)
            return res

        except Exception as e:
            print(f"Error login : {e}")
            raise DomainException(f"Erreur connexion : {e}")


class AdapterSignupPostgres(PortPotsgresSignup):
    def __init__(self, conn, executor):
        self.conn = conn
        self.executor = executor

    def signup(self, doc):
        query = ("INSERT INTO users (pseudo, user_matricule, password, email, role)"
                 "VALUES(%s, %s, %s, %s, %s)")
        params = (doc['pseudo'], doc['matricule'], doc['pwd'], doc['email'], doc['role'])

        try:
            res = self.executor.fetch(query, params, self.conn)
            return res
        except Exception as e:
            print(f"Erreor signup : {e}")
            raise DomainException(f"Erreur inscription : {e}")


    def check_admin(self, email, pseudo):
        query = "SELECT * from users WHERE pseudo = %s OR email = %s"
        params = (pseudo, email)
        try:
            res = self.executor.fetch_one(query, params, self.conn)
            return res
        except Exception as e:
            print(f"Erreur : {e}")
            raise DomainException(f"Erreur checking user : {e}")