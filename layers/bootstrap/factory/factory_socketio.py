from flask_socketio import SocketIO


class SocketFactory:
    """
    Factory for Socket.IO server.
    """

    @staticmethod
    def create_socket(app, config):
        """
        Create SocketIO instance bound to Flask app.
        """

        socketio = SocketIO(
            app,
            cors_allowed_origins=config.cors_allowed_origins,
            async_mode=config.async_mode
        )

        return socketio