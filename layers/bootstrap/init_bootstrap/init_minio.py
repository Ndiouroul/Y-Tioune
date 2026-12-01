import time
from minio.error import S3Error
from config.minio import MinioConfig
from factory.factory_minio import MinioFactory


class MinioInitializer:
    """
    Handles MinIO initialization.
    Only creates buckets explicitly declared in config.
    """

    def __init__(self):
        self.config = MinioConfig()
        self.client = MinioFactory.create_client(self.config)

    # WAIT FOR MINIO
    def wait_until_ready(self, timeout=60, retry_interval=2):
        print("⏳ Waiting for MinIO...")
        start_time = time.time()
        while True:
            try:
                self.client.list_buckets()
                print("✅ MinIO ready")
                return
            except Exception as e:
                elapsed = time.time() - start_time
                if elapsed > timeout:
                    raise TimeoutError(
                        f"❌ MinIO not ready after {timeout}s"
                    ) from e

                print(f"⏳ Retrying in {retry_interval}s...")
                time.sleep(retry_interval)

    # CREATE BUCKET
    def create_bucket_if_not_exists(self, bucket_name):

        try:
            if not self.client.bucket_exists(bucket_name):
                self.client.make_bucket(bucket_name)
                print(f"📦 Bucket created: {bucket_name}")
            else:
                print(f"📦 Bucket already exists: {bucket_name}")
        except S3Error as e:
            raise RuntimeError(
                f"❌ Failed bucket creation: {bucket_name}"
            ) from e

    # RUN INITIALIZATION
    def run(self):
        print("🚀 Starting MinIO initialization...")
        # 1. Wait until MinIO is available
        self.wait_until_ready()

        # 2. Create all buckets from config
        for bucket in self.config.get_all_buckets():
            self.create_bucket_if_not_exists(bucket)

        print("✅ MinIO initialization completed")