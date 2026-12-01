# main_flask.py
from flask import Flask
from flask_socketio import SocketIO
import os
from bootstrap_flask.init_bootstrap.init_flask import FlaskInitializer
from bootstrap_flask.init_bootstrap.init_socketio import SocketInitializer
from routes import init_routes
from handler_flask.consumer.consumer_flask import run_multi_topic_consumer


def create_app():
    # 1. Initialisation du cœur de Flask (Configuration, Templates, Static)
    flask_initializer = FlaskInitializer()
    app = flask_initializer.run()

    # 2. Initialisation du système WebSocket (Socket.IO)
    socket_initializer = SocketInitializer(app)
    socketio_instance = socket_initializer.run()

    # On attache l'instance socketio à l'application pour la transporter partout facilement
    app.socketio = socketio_instance

    # 3. Enregistrement des routes de ton application (API, pages HTML)
    print("📦 Registering routes...")
    init_routes(app)

    return app, app.socketio


# --- ADAPTATION POUR GUNICORN ---
# On extrait la création de l'application au niveau global pour que Gunicorn puisse y accéder
app, socketio = create_app()

# Lancement de la tâche de fond Redpanda (s'exécutera automatiquement dans un thread dédié)
socketio.start_background_task(run_multi_topic_consumer, socketio)
# ---------------------------------


# Ce bloc ne servira plus que si vous lancez manuellement le script en local via `python main_flask.py`
if __name__ == '__main__':
    port = int(os.getenv("FLASK_PORT", 5000))
    print(f"🚀 [SERVER] Application Dash démarrée sur http://0.0.0.0:{port}")

    socketio.run(
        app,
        host="0.0.0.0",
        port=port,
        debug=True
    )