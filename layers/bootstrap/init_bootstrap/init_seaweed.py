import time

from config.seaweed import SeaweedConfig
from factory.factory_seaweed import SeaweedFactory


class SeaweedInitializer:
    """Initialize SeaweedFS buckets (idempotent)."""

    def __init__(self):
        self.config = SeaweedConfig()
        self.client = SeaweedFactory.create_client(self.config)

    def wait_until_ready(self, timeout=60, retry_interval=2):
        print("\u23f3 Waiting for SeaweedFS...")
        start_time = time.time()
        while True:
            try:
                self.client.list_buckets()
                print("\u2705 SeaweedFS ready")
                return
            except Exception as exc:  # noqa: BLE001
                if time.time() - start_time > timeout:
                    raise TimeoutError(
                        f"\u274c SeaweedFS not ready after {timeout}s"
                    ) from exc
                print(f"\u23f3 Retrying in {retry_interval}s...")
                time.sleep(retry_interval)

    def _existing_buckets(self):
        try:
            return {b["Name"] for b in self.client.list_buckets().get("Buckets", [])}
        except Exception:  # noqa: BLE001
            return set()

    def create_bucket_if_not_exists(self, bucket_name):
        if bucket_name in self._existing_buckets():
            print(f"\U0001f4e6 Bucket already exists: {bucket_name}")
            return
        try:
            self.client.create_bucket(Bucket=bucket_name)
            print(f"\U0001f4e6 Bucket created: {bucket_name}")
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                f"\u274c Failed bucket creation: {bucket_name}"
            ) from exc

    def run(self):
        print("\U0001f680 Starting SeaweedFS initialization...")
        self.wait_until_ready()
        for bucket in self.config.get_all_buckets():
            self.create_bucket_if_not_exists(bucket)
        print("\u2705 SeaweedFS initialization completed")
