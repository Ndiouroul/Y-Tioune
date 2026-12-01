import psycopg2
from config.postgres import PostgresConfig


class PostgresFactory:

    @staticmethod
    def create_connection(config: PostgresConfig):

        conn = psycopg2.connect(config.dsn())
        conn.autocommit = True

        return conn