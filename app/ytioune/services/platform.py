"""Raccordement du projet au socle commun Cons (readme_cons §21–§27, §33) : migrations contrôlées, sauvegardes
chiffrées et testées, métriques Prometheus, alertes par e-mail.

Ce fichier est le seul point d'adaptation entre le socle (`..socle`, identique dans tous les projets) et le
modèle de données du projet.
"""
import logging
import os
from datetime import datetime, timedelta

from flask import current_app
from sqlalchemy import select, text

from ..db import Session, get_engine, lock_row
from ..models import JobRun, RoleAssignment, User
from ..socle import backup, migrations, observability
from ..utils import DomainError, new_id, utcnow
from .common import audit, claim_job, finish_job

log = logging.getLogger(__name__.split(".")[0] + ".platform")
SERVICE = "y-tioune"
PREFIX = "ytioune"
ADMIN_ROLES = ("admin",)

# ------------------------------------------------------------------ migrations (§24)
MIGRATIONS = [
    ("0001_user_regional", "Langue et fuseau horaire préférés de l'utilisateur (readme_cons §33)",
     lambda c: (migrations.add_column(c, "users", "language", "VARCHAR(5) NOT NULL DEFAULT 'fr'"),
                migrations.add_column(c, "users", "timezone", "VARCHAR(40) NOT NULL DEFAULT 'Africa/Dakar'"))),
    ("0002_role_expiry", "Rôles temporaires : date d'expiration des attributions (readme_cons §21)",
     lambda c: migrations.add_column(c, "user_roles", "expires_at", "TIMESTAMP NULL")),
    ("0003_ai_reviews", "Analyse IA des produits, factures d'achat et contrats (readme_cons §11, §19.12)",
     lambda c: (migrations.add_column(c, "products", "ai_review", "JSON NULL"),
                migrations.add_column(c, "purchase_invoices", "ai_review", "JSON NULL"),
                migrations.add_column(c, "merchant_contracts", "ai_review", "JSON NULL"))),
    ("0004_system_account", "Compte de l'administrateur système dashwood (créé au bootstrap, invisible)",
     lambda c: migrations.add_column(c, "users", "is_system", "BOOLEAN NOT NULL DEFAULT FALSE")),
    ("0005_generic_products", "Produits génériques : un produit devient réel à sa première entrée de stock",
     lambda c: (migrations.add_column(c, "products", "realized_at", "TIMESTAMP NULL"),
                c.execute(text("UPDATE products SET realized_at = created_at WHERE realized_at IS NULL AND id IN "
                               "(SELECT DISTINCT product_id FROM stock_movements WHERE destination_id IS NOT NULL)")))),
    ("0006_otp_channel", "Canal d'envoi du code de vérification du téléphone (WhatsApp, SMS, email)",
     lambda c: migrations.add_column(c, "phone_verifications", "channel", "VARCHAR(12) NOT NULL DEFAULT ''")),
    ("0007_photos", "Photos : profil des utilisateurs, points de vente, commerçants",
     lambda c: (migrations.add_column(c, "users", "photo", "VARCHAR(255) NOT NULL DEFAULT ''"),
                migrations.add_column(c, "distribution_points", "photo", "VARCHAR(255) NOT NULL DEFAULT ''"),
                migrations.add_column(c, "merchants", "photo", "VARCHAR(255) NOT NULL DEFAULT ''"))),
    ("0008_lots_fifo", "Factures structurées et lots FIFO : fournisseur saisi sur la facture, prix par lot",
     lambda c: ((c.execute(text("ALTER TABLE purchase_invoices ALTER COLUMN supplier_id DROP NOT NULL"))
                 if c.dialect.name == "postgresql" else None),  # SQLite (tests) : schéma neuf, déjà nullable
                migrations.add_column(c, "purchase_invoice_lines", "sale_unit", "VARCHAR(16) NOT NULL DEFAULT ''"),
                migrations.add_column(c, "purchase_lots", "direct_price", "NUMERIC(14,2)"),
                migrations.add_column(c, "purchase_lots", "transformer_price", "NUMERIC(14,2)"),
                migrations.add_column(c, "purchase_lots", "reseller_price", "NUMERIC(14,2)"))),
    ("0009_secretaries", "Comptes secrétaires : rôles délégués par un responsable",
     lambda c: (migrations.add_column(c, "user_roles", "delegate_of_id", "VARCHAR(32) REFERENCES users(id)"),
                migrations.add_column(c, "user_roles", "delegated_from_id", "VARCHAR(32) REFERENCES user_roles(id)"))),
    ("0010_vertical_stock", "Stocks commune / quartier, traçabilité des envois, accord du propriétaire sur les achats",
     lambda c: (migrations.add_column(c, "stock_locations", "commune_id", "VARCHAR(32) REFERENCES communes(id)"),
                migrations.add_column(c, "stock_locations", "quartier_id", "VARCHAR(32) REFERENCES neighborhoods(id)"),
                migrations.add_column(c, "stock_transfers", "transport", "VARCHAR(40) NOT NULL DEFAULT ''"),
                migrations.add_column(c, "stock_transfers", "carrier", "VARCHAR(120) NOT NULL DEFAULT ''"),
                migrations.add_column(c, "stock_transfers", "request_id", "VARCHAR(32)"),
                migrations.add_column(c, "purchase_invoices", "submitted_by_id", "VARCHAR(32) REFERENCES users(id)"),
                migrations.add_column(c, "purchase_invoices", "submitted_at", "TIMESTAMP"),
                migrations.add_column(c, "purchase_invoices", "decision_note", "TEXT NOT NULL DEFAULT ''"),
                migrations.add_column(c, "cash_advances", "approved_by_id", "VARCHAR(32) REFERENCES users(id)"),
                migrations.add_column(c, "cash_advances", "approved_at", "TIMESTAMP"),
                migrations.add_column(c, "cash_advances", "decision_note", "TEXT NOT NULL DEFAULT ''"))),
]


def upgrade():
    return migrations.run(get_engine(), MIGRATIONS)


# ------------------------------------------------------------------ alertes (§27)
def admin_emails():
    rows = Session.scalars(select(User).join(RoleAssignment, RoleAssignment.user_id == User.id)
                           .where(RoleAssignment.role.in_(ADMIN_ROLES), RoleAssignment.active.is_(True))).all()
    owners = Session.scalars(select(User).where(User.is_owner.is_(True))).all() if hasattr(User, "is_owner") else []
    return sorted({u.email for u in list(rows) + list(owners) if u.email and u.state in ("active", "active_incomplete")})


def alert(subject, body):
    """Alerte d'exploitation par e-mail aux administrateurs (jamais de secret dans le corps)."""
    from . import mailer
    sent = 0
    for to in admin_emails():
        try:
            mailer.send_email(to, f"[{SERVICE}] {subject}", "notification", title=subject, body=body, text=body)
            sent += 1
        except Exception:
            log.exception("Alerte non envoyée")
    log.error("ALERTE %s : %s", subject, body)
    return sent


# ------------------------------------------------------------------ sauvegardes (§26)
def backup_dir():
    return os.getenv("BACKUP_DIR", "/backups")


def manager(readonly=False):
    """`readonly` : consultation sans clé (conteneur web : il ne détient pas la clé de chiffrement)."""
    if readonly:
        return backup.Manager(backup_dir(), SERVICE, key=b"")
    return backup.from_env(SERVICE, backup_dir(), on_failure=lambda e: alert(
        f"Échec de sauvegarde ({e.get('action')} {e.get('kind')})", e.get("error", "")))


def enabled():
    return bool(os.getenv("BACKUP_ENCRYPTION_KEY")) and os.path.isdir(backup_dir()) and \
        str(current_app.config.get("DATABASE_URL", "")).startswith("postgresql")


def _files_source():
    from . import storage
    if storage._backend() == "s3":
        return ("s3", storage._s3(), storage._bucket())
    return ("dir", storage._local_root())


def run_backup(files=True):
    m = manager()
    out = [m.backup_postgres(current_app.config["DATABASE_URL"], "ops")]
    if files:
        gb = float(os.getenv("BACKUP_FILES_MAX_GB", "50") or 50)
        out.append(m.backup_files(_files_source(), "files", max_bytes=int(gb * 1024 ** 3)))
    from . import graph
    # Relations ArangoDB : export JSONL chiffré avec l'archive des fichiers (même périodicité ; le graphe se
    # reconstruit aussi depuis PostgreSQL). Étiquette « graph », type « files ».
    if files and graph.g.enabled():
        import tempfile
        with tempfile.TemporaryDirectory(dir=backup_dir()) as tmp:
            graph.export(tmp)
            out.append(m.backup_files(("dir", tmp), "graph"))
    return out


def request_action(actor, action, name=""):
    """Demande d'opération depuis le tableau de bord, exécutée par le worker (qui seul détient la clé)."""
    if action not in ("backup", "verify", "restore_test"):
        raise DomainError("Opération de sauvegarde inconnue.")
    if action == "verify" and not backup.NAME_RE.match(name or ""):
        raise DomainError("Archive invalide.")
    Session.add(JobRun(job="backup_request", key=f"backup_request:{new_id('br_')}", status="pending",
                       details={"action": action, "name": name, "by": getattr(actor, "id", "")}))
    audit(actor, f"backup.{action}_requested", "backup", name or "-")


def _pending_requests():
    done = 0
    while True:
        row = Session.scalar(lock_row(select(JobRun).where(JobRun.job == "backup_request",
                                                           JobRun.status == "pending").limit(1), skip_locked=True))
        if row is None:
            return done
        row.status = "running"
        Session.commit()
        d = dict(row.details or {})
        m = manager()
        try:
            if d.get("action") == "backup":
                result = [e["status"] for e in run_backup(files=True)]
            elif d.get("action") == "verify":
                result = m.verify(d.get("name", ""))["status"]
            else:
                result = m.restore_test(current_app.config["DATABASE_URL"], label="ops")["status"]
            d["result"] = result
            row.status = "done"
        except Exception as exc:
            d["result"], row.status = str(exc)[:200], "failed"
        row.details, row.finished_at = d, utcnow()
        Session.commit()
        done += 1


def scheduled():
    """Appelé à chaque tick du worker : sauvegarde quotidienne, archive des fichiers hebdomadaire, test de
    restauration hebdomadaire, demandes manuelles."""
    if not enabled():
        return "désactivé"
    now = utcnow()
    hour = int(os.getenv("BACKUP_HOUR", "2"))
    report = {"requests": _pending_requests()}
    if now.hour >= hour:
        run = claim_job("backup", f"backup:{now.date().isoformat()}")
        Session.commit()
        if run:
            m = manager()
            files_days = int(os.getenv("BACKUP_FILES_EVERY_DAYS", "7"))
            files = m.due(files_days * 24, kind="files")
            results = run_backup(files=files)
            finish_job(run, **{e["kind"]: e["status"] for e in results})
            Session.commit()
            report["backup"] = [e["status"] for e in results]
    if now.weekday() == int(os.getenv("RESTORE_TEST_WEEKDAY", "6")) and now.hour >= hour + 1:
        iso = now.isocalendar()
        run = claim_job("restore_test", f"restore_test:{iso[0]}-W{iso[1]:02d}")
        Session.commit()
        if run:
            res = manager().restore_test(current_app.config["DATABASE_URL"], label="ops")
            finish_job(run, status=res["status"], tables=res.get("tables", 0))
            Session.commit()
            report["restore_test"] = res["status"]
    return report


def check_accounting_backups():
    """Le service comptable sauvegarde sa propre base (réseau isolé) ; le worker vérifie la fraîcheur et alerte."""
    from . import accounting_client
    try:
        data = accounting_client.call("backups", {}, None) or {}
    except Exception:
        return "injoignable"
    last = (data.get("last_success") or {}).get("at")
    if data.get("enabled") is False:
        return "désactivé"
    if not last or utcnow() - datetime.fromisoformat(last) > timedelta(hours=30):
        alert("Sauvegarde comptable absente depuis plus de 30 h",
              "Vérifiez le conteneur accounting-worker et le volume accounting_backups.")
        return "en retard"
    return "ok"


def overview():
    """Données du tableau de bord : archives, historique, dernier succès par type."""
    m = manager(readonly=True)
    st = m.status()
    return {"enabled": os.path.isdir(backup_dir()), "archives": m.listing()[:30], "history": st.get("history", [])[:20],
            "last_sql": m.last_success("backup", "sql"), "last_files": m.last_success("backup", "files"),
            "last_restore": m.last_success("restore_test", "sql"),
            "requests": Session.scalars(select(JobRun).where(JobRun.job == "backup_request")
                                        .order_by(JobRun.started_at.desc()).limit(10)).all()}


# ------------------------------------------------------------------ métriques (§27)
def _ts(entry):
    try:
        return datetime.fromisoformat(entry["at"]).timestamp() if entry else 0
    except (KeyError, ValueError):
        return 0


def metrics(extra_lines=()):
    m = manager(readonly=True)
    hist = m.status().get("history", [])
    last_failed = {}
    for h in reversed(hist):  # du plus ancien au plus récent : la dernière opération l'emporte
        last_failed[f"{h['action']}:{h.get('kind', '')}"] = 0 if h["status"] == "ok" else 1
    families = [
        (f"{PREFIX}_backup_last_success_timestamp_seconds", "gauge", "Dernière opération de sauvegarde réussie.",
         [(f'{{kind="{label}"}}', _ts(m.last_success(action, kind)))
          for label, action, kind in (("sql", "backup", "sql"), ("files", "backup", "files"),
                                      ("restore_test", "restore_test", "sql"))]),
        (f"{PREFIX}_backup_last_run_failed", "gauge", "1 si la dernière opération de ce type a échoué.",
         [(f'{{operation="{k}"}}', v) for k, v in last_failed.items()]),
    ]
    paths = {"storage": current_app.config.get("STORAGE_PATH", "/tmp"), "backups": backup_dir()}
    text = observability.render(PREFIX, extra=families, paths={k: v for k, v in paths.items() if os.path.isdir(v)})
    return text + "".join(f"{line}\n" for line in extra_lines)
