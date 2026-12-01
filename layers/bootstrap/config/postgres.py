import os


class PostgresConfig:
    """
    Central configuration for PostgreSQL.
    No side effects. Pure configuration layer.
    """

    def __init__(self):

        # CONNECTION (APP DB)
        self.host = os.getenv("POSTGRES_HOST", "localhost")
        self.port = int(os.getenv("POSTGRES_PORT", "5432"))
        self.user = os.getenv("POSTGRES_USER")
        self.password = os.getenv("POSTGRES_PASSWORD")

        # Application database
        self.database = os.getenv("POSTGRES_DB", "db_dash_postgres_pro")

        # ADMIN / BOOTSTRAP DB
        self.admin_database = os.getenv("POSTGRES_ADMIN_DB", "postgres")

        # VALIDATION
        self._validate()

    # VALIDATION
    def _validate(self):

        if not self.host:
            raise ValueError("POSTGRES_HOST is missing")

        if not self.port:
            raise ValueError("POSTGRES_PORT is missing")

        if not self.user:
            raise ValueError("POSTGRES_USER is missing")

        if not self.password:
            raise ValueError("POSTGRES_PASSWORD is missing")

        if not self.database:
            raise ValueError("POSTGRES_DB is missing")

        if not self.admin_database:
            raise ValueError("POSTGRES_ADMIN_DB is missing")

    # CONNECTION STRING
    def dsn(self):
        """
        Return PostgreSQL connection string (libpq format).
        """

        return (
            f"host={self.host} "
            f"port={self.port} "
            f"dbname={self.database} "
            f"user={self.user} "
            f"password={self.password}"
        )

    # ADMIN DSN (IMPORTANT FOR BOOTSTRAP)
    def admin_dsn(self):
        """
        Connection string for bootstrap_flask/admin operations.
        Used to connect to system DB (postgres).
        """

        return (
            f"host={self.host} "
            f"port={self.port} "
            f"dbname={self.admin_database} "
            f"user={self.user} "
            f"password={self.password}"
        )

    # DEBUG
    def __repr__(self):
        return (
            f"<PostgresConfig "
            f"host={self.host} "
            f"db={self.database} "
            f"admin_db={self.admin_database}>"
        )