from bootstrap_flask.config.socketio import SocketConfig
from bootstrap_flask.factory.factory_socketio import SocketFactory


class SocketInitializer:
    """
    Bootstrap initializer for real-time Socket system.
    """

    def __init__(self, flask_app):

        self.config = SocketConfig()
        self.socketio = SocketFactory.create_socket(flask_app, self.config)

    # =========================================================
    # BASIC EVENTS
    # =========================================================
    def register_events(self):

        print("⚡ Registering socket events...")

        @self.socketio.on("connect")
        def handle_connect():
            print("🟢 Client connected")

        @self.socketio.on("disconnect")
        def handle_disconnect():
            print("🔴 Client disconnected")

        @self.socketio.on("message")
        def handle_message(data):
            print(f"📩 Message received: {data}")
            return {"status": "received"}

    # =========================================================
    # BROADCAST HELPERS
    # =========================================================
    def emit_event(self, event_name, data):

        self.socketio.emit(event_name, data)

    # =========================================================
    # RUN
    # =========================================================
    def run(self):

        print("🚀 Starting Socket initialization...")

        self.register_events()

        print("🎉 Socket system ready")

        return self.socketio