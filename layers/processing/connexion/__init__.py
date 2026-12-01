import os
import psycopg2
from psycopg2.extras import RealDictCursor
from minio import Minio
from arango import ArangoClient


class PostgresConfig:
    """Configuration et helper pour PostgreSQL"""
    HOST = os.getenv("POSTGRES_HOST", "localhost")
    PORT = int(os.getenv("POSTGRES_PORT", 5432))
    DB = os.getenv("POSTGRES_DB", "app_db")
    USER = os.getenv("POSTGRES_USER", "postgres")
    PASSWORD = os.getenv("POSTGRES_PASSWORD", "postgres")

    @classmethod
    def create_connection(cls):
        """
        Crée et retourne une connexion PostgreSQL prête à l'emploi.
        Utilise RealDictCursor pour obtenir des dict au lieu de tuples.
        """
        conn = psycopg2.connect(
            host=cls.HOST,
            port=cls.PORT,
            dbname=cls.DB,
            user=cls.USER,
            password=cls.PASSWORD,
            cursor_factory=RealDictCursor
        )
        return conn

class MinioConfig:
    """Configuration et helper pour MinIO"""
    ENDPOINT = os.getenv("MINIO_ENDPOINT", "minio:9000")
    ACCESS_KEY = os.getenv("MINIO_ACCESS_KEY", "minioadmin")
    SECRET_KEY = os.getenv("MINIO_SECRET_KEY", "minioadmin")
    BUCKET = os.getenv("MINIO_DATASETS_BUCKET", "datasets")

    @classmethod
    def create_client(cls):
        """
        Crée et renvoie un client MinIO prêt à l’emploi.
        Exemple: client = MinioConfig.create_client()
        """
        client = Minio(
            endpoint=cls.ENDPOINT,
            access_key=cls.ACCESS_KEY,
            secret_key=cls.SECRET_KEY,
            secure=False  # True si HTTPS, False pour Docker en local
        )
        # Vérifie et crée le bucket si nécessaire
        if not client.bucket_exists(cls.BUCKET):
            client.make_bucket(cls.BUCKET)
        return client



class ArangoConfig:
    """Configuration simplifiée pour ArangoDB en mode ROOT."""

    HOST = os.getenv("ARANGO_HOST", "http://arango:8529")
    DB_NAME = os.getenv("ARANGO_DB", "db_yshops_arango_pro")
    USER = os.getenv("ARANGO_ROOT_USER", "root")
    PASSWORD = os.getenv("ARANGO_ROOT_PASSWORD")

    @classmethod
    def create_connection(cls):
        """
        Initialise la connexion et s'assure que la base de données existe.
        """
        try:
            # 1. Connexion via le bon client officiel python-arango
            client = ArangoClient(hosts=cls.HOST)

            # Connexion temporaire à la base system pour vérifier/créer la DB cible
            sys_db = client.db("_system", username=cls.USER, password=cls.PASSWORD)

            # 2. Vérification et création de la base de données
            if not sys_db.has_database(cls.DB_NAME):
                sys_db.create_database(cls.DB_NAME)
                print(f"✨ Base de données '{cls.DB_NAME}' créée avec succès.")

            # 3. On retourne l'accès direct à la base de données configurée
            return client.db(cls.DB_NAME, username=cls.USER, password=cls.PASSWORD)

        except Exception as e:
            print(f"❌ Erreur lors de la connexion à ArangoDB : {e}")
            raise e