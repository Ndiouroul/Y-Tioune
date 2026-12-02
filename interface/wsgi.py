"""Point d'entrée WSGI de l'application « Maison d'incubation » (Y-Tioune)."""

from __future__ import annotations

from .web.app import create_app

app = create_app()
