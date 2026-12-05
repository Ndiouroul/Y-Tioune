"""Point d'entrée WSGI de l'application opérationnelle (gunicorn wsgi:app)."""
from ytioune import create_app

app = create_app()
