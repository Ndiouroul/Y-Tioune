import click

from .db import Session


def register_cli(app):
    @app.cli.group("ytioune")
    def group():
        """Commandes d'exploitation Y-Thioune."""

    @group.command("tick")
    def tick_cmd():
        """Exécute une fois les tâches planifiées."""
        from .services.jobs import tick
        click.echo(tick())

    @group.command("seed")
    def seed_cmd():
        """Crée les données de démonstration (jamais en production)."""
        if app.config.get("ENV") == "production":
            raise click.ClickException("Interdit en production.")
        from .seed import seed_demo
        seed_demo()
        Session.commit()
        click.echo("Données de démonstration prêtes.")

    @group.command("check-stock")
    def check_stock():
        """Reconstruit les stocks à partir des mouvements et signale les écarts (§8.3)."""
        from .services.inventory import rebuild_check
        problems = rebuild_check()
        click.echo(f"{len(problems)} écart(s)")
        for p in problems:
            click.echo(p)
