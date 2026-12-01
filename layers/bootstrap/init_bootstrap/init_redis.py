from config.redis import RedisConfig
from factory.factory_redis import RedisFactory


class RedisInitializer:
    """
    Bootstrap initializer for Redis.
    """

    def __init__(self):

        self.config = RedisConfig()
        self.client = RedisFactory.create_client(self.config)

    # =========================================================
    # HEALTH CHECK
    # =========================================================
    def health_check(self):

        print("🔍 Checking Redis connection...")

        if self.client.ping():
            print("✅ Redis is alive")
        else:
            raise Exception("❌ Redis is not responding")

    # =========================================================
    # INITIAL KEYS (OPTIONAL BOOTSTRAP DATA)
    # =========================================================
    def seed(self):

        print("🌱 Seeding Redis initial keys...")

        self.client.set("system:status", "initialized")
        self.client.set("system:version", "1.0")

        print("✅ Redis seed completed")

    # =========================================================
    # RUN
    # =========================================================
    def run(self):

        try:

            print("🚀 Starting Redis initialization...")

            self.health_check()
            self.seed()

            print("🎉 Redis initialization completed")

        except Exception as e:

            print("❌ Redis initialization failed")
            raise e