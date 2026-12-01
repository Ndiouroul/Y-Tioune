from factory.factory_airflow import AirflowFactory
from config.airflow import AirflowConfig
import subprocess


class AirflowInitializer:
    """
    Bootstrap initializer for Apache Airflow metadata database.
    """

    def __init__(self):

        self.config = AirflowConfig()

        # admin connection (postgres system DB)
        self.admin_conn = AirflowFactory.create_admin_connection(self.config)
        self.admin_cursor = self.admin_conn.cursor()

        # airflow connection (target DB)
        self.conn = None
        self.cursor = None

    # 1. CREATE DATABASE IF NOT EXISTS
    def ensure_database(self):

        # print("🧱 Checking Airflow database...")

        self.admin_cursor.execute("""
            SELECT 1 FROM pg_database WHERE datname = %s;
        """, (self.config.database,))

        exists = self.admin_cursor.fetchone()

        if not exists:
            # print(f"✨ Creating database: {self.config.database}")

            self.admin_cursor.execute(
                f"CREATE DATABASE {self.config.database};"
            )
        # else:
        #     print(f"✅ Database exists: {self.config.database}")

    # 2. CONNECT TO AIRFLOW DB
    def connect_airflow_db(self):

        print("🔌 Connecting to Airflow DB...")

        self.conn = AirflowFactory.create_connection(self.config)
        self.cursor = self.conn.cursor()

    # 3. RUN AIRFLOW MIGRATIONS
    def run_migrations(self):

        # print("⚙️ Running Airflow migrations...")

        subprocess.run(
            [
                "airflow",
                "db",
                "migrate"
            ],
            check=True
        )

    # 4. CREATE ADMIN USER
    def create_admin_user(self):

        # print("👤 Creating Airflow admin user...")

        subprocess.run(
            [
                "airflow",
                "users",
                "create",
                "--username", "admin",
                "--password", "admin",
                "--firstname", "admin",
                "--lastname", "admin",
                "--role", "Admin",
                "--email", "admin@example.com"
            ],
            check=True
        )

    # MAIN RUN
    def run(self):

        try:

            # print("🚀 Starting Airflow initialization...")

            self.ensure_database()
            self.connect_airflow_db()

            self.run_migrations()
            self.create_admin_user()

            self.conn.commit()

            print("✅ Airflow initialized successfully")

        except Exception as e:

            print("❌ Airflow initialization failed")
            self.admin_conn.rollback()
            raise e