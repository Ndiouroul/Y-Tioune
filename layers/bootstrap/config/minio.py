import os


class MinioConfig:
    """
    Central configuration for MinIO.
    Defines endpoints + all system buckets in one place.
    """

    def __init__(self):

        # CONNECTION CONFIG

        self.endpoint = os.getenv("MINIO_ENDPOINT", "minio:9000")
        self.access_key = os.getenv("MINIO_ACCESS_KEY")
        self.secret_key = os.getenv("MINIO_SECRET_KEY")
        self.secure = os.getenv("MINIO_SECURE", "False").lower() == "true"

        # BUCKET STATE (SYSTEM DESIGN)

        self.main_bucket = os.getenv("MINIO_BUCKET", "dash-storage")
        self.raw_bucket = os.getenv("MINIO_RAW_BUCKET", "raw-data")
        self.models_bucket = os.getenv("MINIO_MODELS_BUCKET", "models")
        self.geonames_bucket = os.getenv("MINIO_GONAMES_BUCKET", "geonames")
        self.processed_data_text_bucket = os.getenv("MINIO_PROCESSED_TEXT_BUCKET", "processed_data_text")
        self.era5_bucket = os.getenv("MINIO_ERA5_BUCKET", "era5")
        self.file_bucket = os.getenv("MINIO_FILE_BUCKET", "file")
        self.torrents_bucket = os.getenv("MINIO_TORRENT_BUCKET", "torrents")
        self.checkpoints_bucket = os.getenv("MINIO_CHECKPOINTS_BUCKET", "checkpoints")
        self.datasets_bucket = os.getenv("MINIO_DATASETS_BUCKET", "datasets")
        self.logs_bucket = os.getenv("MINIO_LOGS_BUCKET", "logs")
        self.backups_bucket = os.getenv("MINIO_BACKUPS_BUCKET", "backups")

        # VALIDATION

        self._validate()

    def _validate(self):
        """
        Ensure required configuration exists.
        """
        if not self.endpoint:
            raise ValueError("MINIO_ENDPOINT is missing")

        if not self.access_key:
            raise ValueError("MINIO_ACCESS_KEY is missing")

        if not self.secret_key:
            raise ValueError("MINIO_SECRET_KEY is missing")

        if not self.main_bucket:
            raise ValueError("MINIO_BUCKET is missing")


    # BUCKET STATE ACCESS

    def get_all_buckets(self):
        """
        Returns all buckets that should exist in MinIO.
        Used by bootstrap_flask initializer.
        """
        return [
            self.main_bucket,
            self.raw_bucket,
            self.models_bucket,
            self.geonames_bucket,
            self.processed_data_text_bucket,
            self.era5_bucket,
            self.torrents_bucket,
            self.checkpoints_bucket,
            self.datasets_bucket,
            self.logs_bucket,
            self.backups_bucket,
            self.file_bucket
        ]

    def get_pipeline_buckets(self):
        """
        Only data pipeline buckets.
        """
        return [
            self.raw_bucket,
        ]

    def get_ml_buckets(self):
        """
        Only ML-related storage.
        """
        return [
            self.models_bucket,
            self.checkpoints_bucket,
            self.datasets_bucket,
        ]

    def get_system_buckets(self):
        """
        System/infra buckets.
        """
        return [
            self.logs_bucket,
            self.backups_bucket,
        ]

    def __repr__(self):
        return f"<MinioConfig endpoint={self.endpoint} main_bucket={self.main_bucket}>"