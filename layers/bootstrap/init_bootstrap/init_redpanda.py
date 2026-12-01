from config.redpanda import RedpandaConfig
from factory.factory_redpanda import RedpandaFactory


class RedpandaInitializer:
    """
    Bootstrap initializer for Redpanda event system.
    """

    def __init__(self):

        self.config = RedpandaConfig()
        self.producer = RedpandaFactory.create_producer(self.config)

        # topics essentiels de ton système Dash
        self.topics = [
            "ingestion.raw",
            "processing.cleaned",
            "training.dataset",
            "model.inference",
            "rl.actions",
            "system.logs"
        ]

    # =========================================================
    # HEALTH CHECK
    # =========================================================
    def health_check(self):

        print("🔍 Checking Redpanda broker...")

        try:
            self.producer.list_topics(timeout=5)
            print("✅ Redpanda is reachable")
        except Exception as e:
            raise Exception(f"❌ Redpanda not reachable: {e}")

    # =========================================================
    # TOPICS SETUP
    # =========================================================
    def create_topics(self):

        print("📦 Ensuring topics exist...")

        from confluent_kafka.admin import AdminClient, NewTopic

        admin = AdminClient({
            "bootstrap.servers": self.config.bootstrap_servers
        })

        existing = admin.list_topics(timeout=5).topics

        new_topics = []

        for topic in self.topics:

            if topic not in existing:
                new_topics.append(NewTopic(topic, num_partitions=1, replication_factor=1))

        if new_topics:
            fs = admin.create_topics(new_topics)

            for t, f in fs.items():
                try:
                    f.result()
                    print(f"✨ Created topic: {t}")
                except Exception as e:
                    print(f"⚠️ Topic {t} error: {e}")
        else:
            print("✅ All topics already exist")

    # =========================================================
    # RUN
    # =========================================================
    def run(self):

        try:

            print("🚀 Starting Redpanda initialization...")

            self.health_check()
            self.create_topics()

            print("🎉 Redpanda initialized successfully")

        except Exception as e:

            print("❌ Redpanda initialization failed")
            raise e