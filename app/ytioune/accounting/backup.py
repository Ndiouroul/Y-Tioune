"""Sauvegarde de la base comptable par le service comptable lui-même (readme_cons §26).

La base comptable est sur un réseau isolé : seul le service comptable y accède. Son worker la sauvegarde chaque
jour (chiffrée, vérifiée, rétention) dans son propre volume et la teste par restauration chaque semaine.
L'API comptable expose l'état en lecture seule ; le worker applicatif alerte si la sauvegarde est en retard.
"""
import logging
import os

from ..socle import backup
from ..socle.backup import utcnow

log = logging.getLogger(__name__)
SERVICE = __name__.split(".")[0] + "-accounting"


def directory():
    return os.getenv("ACCOUNTING_BACKUP_DIR", "")


def enabled():
    return bool(directory() and os.getenv("BACKUP_ENCRYPTION_KEY")
                and (os.getenv("ACCOUNTING_DATABASE_URL") or "").startswith("postgresql"))


def manager(readonly=False):
    if readonly:
        return backup.Manager(directory(), SERVICE, key=b"")
    return backup.from_env(SERVICE, directory(), on_failure=lambda e: log.error(
        "ALERTE sauvegarde comptable %s %s : %s", e.get("action"), e.get("kind"), e.get("error")))


def scheduled():
    """Appelé à chaque cycle du worker comptable (seul processus de ce type) : décisions par l'état enregistré."""
    if not enabled():
        return None
    now = utcnow()
    hour = int(os.getenv("BACKUP_HOUR", "2"))
    m = manager()
    dsn = os.environ["ACCOUNTING_DATABASE_URL"]
    done = []
    if now.hour >= hour and m.due(24):
        done.append(m.backup_postgres(dsn, "acc")["status"])
    if now.weekday() == int(os.getenv("RESTORE_TEST_WEEKDAY", "6")) and now.hour >= hour + 1 \
            and m.due(6 * 24, action="restore_test"):
        done.append(m.restore_test(dsn, label="acc")["status"])
    return done


def overview():
    if not directory():
        return {"enabled": False, "archives": [], "history": [], "last_success": None}
    m = manager(readonly=True)
    return {"enabled": enabled() or os.path.isdir(directory()), "archives": m.listing()[:30],
            "history": m.status().get("history", [])[:20], "last_success": m.last_success("backup", "sql"),
            "last_restore": m.last_success("restore_test", "sql")}
