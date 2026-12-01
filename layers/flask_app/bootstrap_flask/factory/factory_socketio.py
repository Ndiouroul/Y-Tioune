# bootstrap_flask/factory/factory_socketio.py
from flask_socketio import SocketIO

# ✅ Remplacer "eventlet" par "threading" pour être compatible avec gthread de Gunicorn
socketio = SocketIO(
    cors_allowed_origins="*",
    async_mode="threading",  # 💥 MODIFIÉ ICI
    logger=True,
    engineio_logger=True
)


class SocketFactory:
    @staticmethod
    def create_socket(app, config):
        # On peut aussi s'assurer que si config.async_mode change, il est répercuté
        if hasattr(config, 'async_mode'):
            socketio.async_mode = config.async_mode

        socketio.init_app(app)
        return socketio