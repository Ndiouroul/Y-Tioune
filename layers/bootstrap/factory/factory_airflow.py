import psycopg2


class AirflowFactory:
    """
    Factory responsible for creating PostgreSQL connections
    for Airflow metadata database.
    """

    @staticmethod
    def create_connection(config):
        """
        Create a psycopg2 connection to Airflow DB.
        """

        conn = psycopg2.connect(
            host=config.host,
            port=config.port,
            dbname=config.database,
            user=config.user,
            password=config.password
        )

        conn.autocommit = True  # important for bootstrap_flask operations

        return conn


    @staticmethod
    def create_admin_connection(config):
        """
        Connection to system DB (postgres) for:
        - CREATE DATABASE airflow
        - admin operations
        """

        conn = psycopg2.connect(
            host=config.host,
            port=config.port,
            dbname=config.admin_database,
            user=config.user,
            password=config.password
        )

        conn.autocommit = True

        return conn