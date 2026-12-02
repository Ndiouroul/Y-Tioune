import boto3
from botocore.config import Config as BotoConfig

from config.seaweed import SeaweedConfig


class SeaweedFactory:
    """Responsible only for creating SeaweedFS (S3-compatible) clients."""

    @staticmethod
    def create_client(config: SeaweedConfig):
        return boto3.client(
            "s3",
            endpoint_url=config.endpoint,
            aws_access_key_id=config.access_key,
            aws_secret_access_key=config.secret_key,
            region_name=getattr(config, "region", "us-east-1"),
            config=BotoConfig(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
            ),
        )
