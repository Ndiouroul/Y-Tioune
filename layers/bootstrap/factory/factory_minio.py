from minio import Minio

from config.minio import MinioConfig


class MinioFactory:
    """
    Responsible only for creating MinIO clients.
    No infrastructure initialization here.
    """

    @staticmethod
    def create_client(config: MinioConfig) -> Minio:
        return Minio(
            endpoint=config.endpoint,
            access_key=config.access_key,
            secret_key=config.secret_key,
            secure=config.secure
        )
