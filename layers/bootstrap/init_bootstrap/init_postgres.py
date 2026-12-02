import json
from factory.factory_postgres import PostgresFactory
from config.postgres import PostgresConfig


class PostgresInitializer:

    def __init__(self):
        self.config = PostgresConfig()
        self.conn = None
        self.cursor = None

    # 1. CREATE DATABASE (ADMIN LEVEL)
    def create_database_if_not_exists(self):

        print("🔐 Checking database existence...")

        admin_config = PostgresConfig()
        admin_config.database = self.config.admin_database

        admin_conn = PostgresFactory.create_connection(admin_config)
        admin_conn.autocommit = True
        admin_cursor = admin_conn.cursor()

        db_name = self.config.database

        admin_cursor.execute("""
                             SELECT 1
                             FROM pg_database
                             WHERE datname = %s
                             """, (db_name,))

        exists = admin_cursor.fetchone()

        if not exists:
            # print(f"🆕 Creating database: {db_name}")

            admin_cursor.execute(
                "CREATE DATABASE " + db_name
            )
        # else:
        #     print(f"✅ Database already exists: {db_name}")

        admin_cursor.close()
        admin_conn.close()

    # 2. CONNECT TO APP DATABASE
    def connect_app_db(self):

        # print("🔗 Connecting to application database...")

        self.conn = PostgresFactory.create_connection(self.config)
        self.cursor = self.conn.cursor()

    # 3. SCHEMA CREATION
    def ensure_schema(self):

        tables_to_create = {

            "users": """
                CREATE TABLE IF NOT EXISTS users(
                    user_matricule VARCHAR(50) PRIMARY KEY,
                    email VARCHAR(255) UNIQUE NOT NULL,
                    pseudo VARCHAR(30) UNIQUE NOT NULL,
                    telephone VARCHAR(9),
                    role VARCHAR(10),
                    password TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """,

            "localites": """
                CREATE TABLE IF NOT EXISTS localites(
                    name_locality VARCHAR(50) PRIMARY KEY,
                    code VARCHAR(3) UNIQUE NOT NULL,
                    town VARCHAR(50) UNIQUE NOT NULL,
                    lon DOUBLE PRECISION NOT NULL,
                    lat DOUBLE PRECISION NOT NULL,
                    processing VARCHAR(9) DEFAULT 'pending',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """,

            "datas_meteo": """
                CREATE TABLE IF NOT EXISTS datas_meteo(
                    id BIGSERIAL,
                    location VARCHAR(255),
                    date_data DATE NOT NULL,
                    heure TIME NOT NULL,
                    datetime_data TIMESTAMP NOT NULL,
                    annee INTEGER,
                    mois INTEGER,
                    jour INTEGER,
                    lon DOUBLE PRECISION NOT NULL,
                    lat DOUBLE PRECISION NOT NULL,
                    temperature_2m FLOAT,
                    precipitation_total FLOAT,
                    pression_surface FLOAT,
                    dewpoint_2m FLOAT,
                    vent_u_10m FLOAT,
                    vent_v_10m FLOAT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (id, datetime_data)
                );
            """,

            "ingestion_era5": """
                CREATE TABLE IF NOT EXISTS ingestion_era5(
                    id BIGSERIAL PRIMARY KEY,
                    code VARCHAR(3),
                    name_country VARCHAR(30),
                    year_data INTEGER DEFAULT 1974,
                    month_data INTEGER default 1,
                    name_seaweed VARCHAR(50) default 'pending',
                    status_era5 VARCHAR(9) DEFAULT 'pending',
                    bucket VARCHAR(30) default 'era5',
                    download_data_meteo VARCHAR(9) DEFAULT 'done',
                    processing VARCHAR(9) default 'pending',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
            """,

            "ingestion_geonames": """
                CREATE TABLE IF NOT EXISTS ingestion_geonames(
                    id BIGSERIAL PRIMARY KEY,
                    code VARCHAR(3),
                    code_3 VARCHAR(3),
                    name_country VARCHAR(50),
                    name_seaweed VARCHAR(70) default 'pending',
                    bucket VARCHAR(20) default 'geonames',
                    download_data_country VARCHAR(9) DEFAULT 'pending',
                    processing VARCHAR(9) default 'pending',
                    status_era5 VARCHAR(9) default 'pending',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
            """,

            "ingestion_youtube": """
                CREATE TABLE IF NOT EXISTS ingestion_youtube(
                    id BIGSERIAL PRIMARY KEY,
                    url TEXT,
                    name_seaweed VARCHAR(70) default 'pending',
                    bucket VARCHAR(30) default 'youtube',
                    download VARCHAR(9) default 'pending',
                    processing VARCHAR(9) default 'pending',
                    source_data VARCHAR(15) default 'youtube',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
            """,

            "ingestion_magnet": """
                CREATE TABLE IF NOT EXISTS ingestion_magnet(
                    id BIGSERIAL PRIMARY KEY,
                    magnet TEXT default 'none',
                    name_seaweed VARCHAR(50) default 'pending',
                    name_file VARCHAR(255) default 'none',
                    bucket VARCHAR(30) default 'torrents',
                    download VARCHAR(9) default 'pending',
                    processing VARCHAR(9) default 'pending',
                    source_data VARCHAR(30),
                    type_data VARCHAR(15),
                    date_download_started TIMESTAMP,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
            """,
            "ingestion_torrent_url": """
                CREATE TABLE IF NOT EXISTS ingestion_torrent_url(
                    id BIGSERIAL PRIMARY KEY,
                    url TEXT,
                    page INTEGER DEFAULT 1,
                    download VARCHAR(9) default 'pending',
                    source_data VARCHAR(30),
                    type_data VARCHAR(15),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
            """,

            "ingestion_flask_file": """
                CREATE TABLE IF NOT EXISTS ingestion_flask_file(
                    id BIGSERIAL PRIMARY KEY,
                    name_seaweed VARCHAR(50) default 'pending',
                    bucket VARCHAR(30) default 'file',
                    download VARCHAR(9) default 'pending',
                    processing VARCHAR(9) default 'pending',
                    type_data VARCHAR(15),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
            """

        }

        for table_name, sql in tables_to_create.items():

            self.cursor.execute("""
                SELECT EXISTS (
                    SELECT FROM information_schema.tables
                    WHERE table_schema = 'public'
                    AND table_name = %s
                );
            """, (table_name,))

            exists = self.cursor.fetchone()[0]

            if not exists:
                print(f"✨ Creating table: {table_name}")
                self.cursor.execute(sql)
            else:
                print(f"✅ Table exists: {table_name}")

    # 4. TIMESCALE ENABLE
    def enable_timescale(self):

        # print("⚡ Activating TimescaleDB...")

        self.cursor.execute(
            "CREATE EXTENSION IF NOT EXISTS timescaledb;"
        )

        self.cursor.execute("""
            SELECT to_regclass('datas_meteo');
        """)

        if self.cursor.fetchone()[0]:

            self.cursor.execute("""
                SELECT create_hypertable(
                    'datas_meteo',
                    'datetime_data',
                    chunk_time_interval => interval '1 month',
                    if_not_exists => TRUE
                );
            """)

            self.cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_meteo_datetime
                ON datas_meteo(datetime_data);
            """)

            # self.cursor.execute("""
            #     CREATE INDEX IF NOT EXISTS idx_meteo_location
            #     ON datas_meteo(code);
            # """)

            self.cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_meteo_coords
                ON datas_meteo(lat, lon);
            """)

    # 5. SEED DATA
    # def seed_bbox(self):
    #
    #     codes_pays = [
    #         {"code": "DZ", "nom": "Algérie", "status": "pending", "bbox": [37.1, -8.7, 18.9, 11.9]},
    #         {"code": "AO", "nom": "Angola", "status": "pending", "bbox": [-4.4, 11.6, -18.0, 24.1]},
    #         {"code": "BJ", "nom": "Bénin", "status": "pending", "bbox": [12.5, 0.7, 6.2, 3.9]},
    #         {"code": "BW", "nom": "Botswana", "status": "pending", "bbox": [-17.8, 19.9, -26.9, 29.4]},
    #         {"code": "BF", "nom": "Burkina Faso", "status": "pending", "bbox": [15.1, -5.5, 9.4, 2.4]},
    #         {"code": "BI", "nom": "Burundi", "status": "pending", "bbox": [-2.3, 29.0, -4.5, 30.9]},
    #         {"code": "CM", "nom": "Cameroun", "status": "pending", "bbox": [13.1, 8.5, 1.6, 16.2]},
    #         {"code": "CV", "nom": "Cap-Vert", "status": "ras", "bbox": [17.2, -25.4, 14.8, -22.6]},
    #         {"code": "CF", "nom": "Centrafrique", "status": "pending", "bbox": [11.0, 14.4, 2.2, 27.5]},
    #         {"code": "TD", "nom": "Tchad", "status": "pending", "bbox": [23.5, 13.4, 7.4, 24.0]},
    #         {"code": "KM", "nom": "Comores", "status": "pending", "bbox": [-11.3, 43.0, -13.0, 44.6]},
    #         {"code": "CG", "nom": "Congo", "status": "pending", "bbox": [3.7, 11.0, -5.0, 18.6]},
    #         {"code": "CD", "nom": "RDC", "status": "pending", "bbox": [5.4, 12.2, -13.5, 31.3]},
    #         {"code": "CI", "nom": "Côte d’Ivoire", "status": "pending", "bbox": [10.7, -8.7, 4.3, -2.5]},
    #         {"code": "DJ", "nom": "Djibouti", "status": "pending", "bbox": [12.8, 41.7, 10.9, 43.5]},
    #         {"code": "EG", "nom": "Égypte", "status": "pending", "bbox": [31.7, 24.7, 22.0, 36.9]},
    #         {"code": "GQ", "nom": "Guinée équatoriale", "status": "pending", "bbox": [3.8, 8.4, 0.9, 11.4]},
    #         {"code": "ER", "nom": "Érythrée", "status": "pending", "bbox": [18.0, 36.4, 12.3, 43.1]},
    #         {"code": "SZ", "nom": "Eswatini", "status": "pending", "bbox": [-25.7, 30.8, -27.3, 32.1]},
    #         {"code": "ET", "nom": "Éthiopie", "status": "pending", "bbox": [14.9, 32.9, 3.4, 47.9]},
    #         {"code": "GA", "nom": "Gabon", "status": "pending", "bbox": [2.3, 8.7, -3.9, 14.5]},
    #         {"code": "GM", "nom": "Gambie", "status": "ras", "bbox": [13.8, -16.9, 13.0, -13.7]},
    #         {"code": "GH", "nom": "Ghana", "status": "pending", "bbox": [11.2, -3.3, 4.5, 1.3]},
    #         {"code": "GN", "nom": "Guinée", "status": "ras", "bbox": [12.7, -15.1, 7.2, -7.6]},
    #         {"code": "GW", "nom": "Guinée-Bissau", "status": "ras", "bbox": [12.7, -16.9, 10.9, -13.6]},
    #         {"code": "KE", "nom": "Kenya", "status": "pending", "bbox": [5.0, 33.9, -4.7, 41.9]},
    #         {"code": "LS", "nom": "Lesotho", "status": "pending", "bbox": [-28.6, 27.0, -30.7, 29.5]},
    #         {"code": "LR", "nom": "Liberia", "status": "pending", "bbox": [8.6, -11.5, 4.3, -7.3]},
    #         {"code": "LY", "nom": "Libye", "status": "pending", "bbox": [33.2, 9.3, 19.5, 25.2]},
    #         {"code": "MG", "nom": "Madagascar", "status": "pending", "bbox": [-11.9, 43.2, -25.6, 50.5]},
    #         {"code": "MW", "nom": "Malawi", "status": "pending", "bbox": [-9.4, 32.6, -17.2, 35.9]},
    #         {"code": "ML", "nom": "Mali", "status": "ras", "bbox": [25.0, -12.0, 10.1, 4.3]},
    #         {"code": "MR", "nom": "Mauritanie", "status": "ras", "bbox": [27.3, -17.1, 14.7, -4.8]},
    #         {"code": "MU", "nom": "Maurice", "status": "pending", "bbox": [-19.9, 56.0, -20.6, 57.8]},
    #         {"code": "MA", "nom": "Maroc", "status": "pending", "bbox": [35.9, -13.2, 27.6, -1.0]},
    #         {"code": "MZ", "nom": "Mozambique", "status": "pending", "bbox": [-10.5, 30.2, -26.9, 40.8]},
    #         {"code": "NA", "nom": "Namibie", "status": "pending", "bbox": [-16.9, 11.7, -28.9, 25.3]},
    #         {"code": "NE", "nom": "Niger", "status": "pending", "bbox": [23.5, 0.1, 11.7, 15.9]},
    #         {"code": "NG", "nom": "Nigeria", "status": "pending", "bbox": [13.9, 2.7, 4.2, 14.7]},
    #         {"code": "RW", "nom": "Rwanda", "status": "pending", "bbox": [-1.0, 28.8, -2.9, 30.9]},
    #         {"code": "ST", "nom": "Sao Tomé", "status": "pending", "bbox": [1.7, 6.4, 0.0, 7.5]},
    #         {"code": "SN", "nom": "Sénégal", "status": "ras", "bbox": [16.7, -17.5, 12.3, -11.3]},
    #         {"code": "SC", "nom": "Seychelles", "status": "pending", "bbox": [-4.3, 46.2, -10.2, 56.3]},
    #         {"code": "SL", "nom": "Sierra Leone", "status": "pending", "bbox": [10.0, -13.4, 6.9, -10.3]},
    #         {"code": "SO", "nom": "Somalie", "status": "pending", "bbox": [12.0, 40.9, -1.7, 51.4]},
    #         {"code": "ZA", "nom": "Afrique du Sud", "status": "pending", "bbox": [-22.1, 16.4, -34.8, 32.9]},
    #         {"code": "SS", "nom": "Soudan du Sud", "status": "pending", "bbox": [12.2, 23.4, 3.5, 35.9]},
    #         {"code": "SD", "nom": "Soudan", "status": "pending", "bbox": [22.2, 21.8, 8.7, 38.6]},
    #         {"code": "TZ", "nom": "Tanzanie", "status": "pending", "bbox": [-0.9, 29.3, -11.7, 40.5]},
    #         {"code": "TG", "nom": "Togo", "status": "pending", "bbox": [11.1, -0.2, 6.1, 1.8]},
    #         {"code": "TN", "nom": "Tunisie", "status": "pending", "bbox": [37.5, 7.5, 30.2, 11.6]},
    #         {"code": "UG", "nom": "Ouganda", "status": "pending", "bbox": [4.3, 29.5, -1.5, 35.0]},
    #         {"code": "ZM", "nom": "Zambie", "status": "pending", "bbox": [-8.2, 21.9, -18.1, 33.7]},
    #         {"code": "ZW", "nom": "Zimbabwe", "status": "pending", "bbox": [-15.6, 25.2, -22.4, 33.1]}
    #     ]
    #
    #     for p in codes_pays:
    #
    #         self.cursor.execute("""
    #             INSERT INTO bbox(code, nom, status, bbox)
    #             VALUES (%s, %s, %s, %s)
    #             ON CONFLICT (code) DO NOTHING;
    #         """, (
    #             p["code"],
    #             p["nom"],
    #             p["status"],
    #             json.dumps({
    #                 "north": p["bbox"][0],
    #                 "west": p["bbox"][1],
    #                 "south": p["bbox"][2],
    #                 "east": p["bbox"][3]
    #             })
    #         ))


# 6. RUN ENTRYPOINT
    def run(self):
        print("🚀 Starting PostgreSQL initialization...")

        # 1. Create DB (safe bootstrap_flask step)
        self.create_database_if_not_exists()

        # 2. Connect to app DB
        self.connect_app_db()

        # ✅ CORRECTION : On crée d'abord les tables, puis on applique TimescaleDB
        self.ensure_schema()
        self.enable_timescale()
        # self.seed_bbox()
        self.conn.commit()
        print("✅ PostgreSQL initialized successfully")
