from routes.routes import route_blueprint


def init_routes(app):
    """
    Enregistre le blueprint et initialise les services tiers
    comme le limiter de débit (Rate Limiter).
    """
    # Si tu utilises Flask-Limiter, décommente les lignes suivantes :
    # from .routes import limiter
    # limiter.init_app(flask_app)

    app.register_blueprint(route_blueprint)

