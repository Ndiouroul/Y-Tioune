import os


class AirflowConfig:

    def __init__(self):

        self.host = os.getenv("AIRFLOW_HOST", "postgres")
        self.port = int(os.getenv("AIRFLOW_PORT", "5432"))

        self.user = os.getenv("AIRFLOW_USER")
        self.password = os.getenv("AIRFLOW_PASSWORD")

        self.database = os.getenv("AIRFLOW_DB")
        self.admin_database = os.getenv("AIRFLOW_ADMIN_DB", "postgres")

        self._validate()

    def _validate(self):

        if not self.database:
            raise ValueError("AIRFLOW_DB missing")

        if not self.user:
            raise ValueError("AIRFLOW_USER missing")

        if not self.password:
            raise ValueError("AIRFLOW_PASSWORD missing")

    def dsn(self):

        return (
            f"host={self.host} "
            f"port={self.port} "
            f"dbname={self.database} "
            f"user={self.user} "
            f"password={self.password}"
        )

    def admin_dsn(self):

        return (
            f"host={self.host} "
            f"port={self.port} "
            f"dbname={self.admin_database} "
            f"user={self.user} "
            f"password={self.password}"
        )