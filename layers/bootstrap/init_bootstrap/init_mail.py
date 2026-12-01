from config.mail import MailConfig
from factory.factory_mail import MailFactory


class MailInitializer:
    """
    Bootstrap initializer for SMTP email system.
    """

    def __init__(self):

        self.config = MailConfig()
        self.client = None

    # =========================================================
    # CONNECT
    # =========================================================
    def connect(self):

        print("📧 Connecting to SMTP server...")

        try:
            self.client = MailFactory.create_client(self.config)
            print("✅ SMTP connected successfully")

        except Exception as e:
            raise Exception(f"❌ SMTP connection failed: {e}")

    # =========================================================
    # TEST (OPTIONAL)
    # =========================================================
    def test_connection(self):

        print("🧪 Testing email system...")

        try:
            # simple noop test
            self.client.noop()
            print("✅ SMTP is responsive")

        except Exception as e:
            raise Exception(f"❌ SMTP test failed: {e}")

    # =========================================================
    # RUN
    # =========================================================
    def run(self):

        print("🚀 Starting Mail initialization...")

        self.connect()
        self.test_connection()

        print("🎉 Mail system ready")