"""Exigences communes readme_cons §21–§27, §33 (test généré depuis socle/tests/project_socle_template.py) :
migrations, identifiants de requête, versions des clients, métriques, rôles temporaires, préférences
régionales, demandes de sauvegarde, reprise d'événements comptables, liens signés, client Y-GPU."""
from datetime import timedelta

from sqlalchemy import select

from ytioune.db import Session, get_engine
from ytioune.models import JobRun, RoleAssignment, User
from ytioune.socle import medialink, migrations, versioning, ygpu_client
from ytioune.utils import utcnow


def test_migrations_registered(app):
    ids = {m["id"] for m in migrations.history(get_engine())}
    assert {"0001_user_regional", "0002_role_expiry"} <= ids
    from ytioune.services import platform
    assert platform.upgrade() == []


def test_request_ids_and_api_version(client):
    r = client.get("/api/v1/metrics", headers={"X-Request-ID": "abc-123", "X-Correlation-ID": "corr-9"})
    assert r.headers["X-Request-ID"] == "abc-123" and r.headers["X-Correlation-ID"] == "corr-9"
    assert r.headers["X-API-Version"] == "1"
    r = client.get("/api/v1/metrics", headers={"X-Request-ID": "bad id <x>"})
    assert len(r.headers["X-Request-ID"]) == 32


def test_client_version_refused(app, client):
    app.config["MIN_CLIENT_VERSIONS"] = "desktop=2.0.0"
    app.before_request_funcs[None] = [f for f in app.before_request_funcs[None] if f.__name__ != "_client_version"]
    versioning.install(app)
    r = client.get("/api/v1/metrics", headers={"X-Client-Version": "desktop/1.0.0"})
    assert r.status_code == 426 and r.json["code"] == "CLIENT_VERSION_UNSUPPORTED"
    assert client.get("/api/v1/metrics", headers={"X-Client-Version": "desktop/2.1.0"}).status_code != 426


def test_metrics_protected_and_complete(app, client):
    app.config["SERVICE_TOKEN"] = "s" * 40
    assert client.get("/api/v1/metrics").status_code in (401, 403)
    r = client.get("/api/v1/metrics", headers={"Authorization": "Bearer " + "s" * 40})
    body = r.get_data(as_text=True)
    assert r.status_code == 200
    for name in ("ytioune_http_requests_total", "ytioune_http_request_duration_seconds_bucket",
                 "ytioune_backup_last_success_timestamp_seconds", "ytioune_outbox_events_total"):
        assert name in body, name


def test_temporary_role_expires(app):
    from ytioune.services import access
    u = User(email="temp-role@test.local", state="active")
    Session.add(u)
    Session.flush()
    ra = RoleAssignment(user_id=u.id, role="accountant", scope_type="global")
    Session.add(ra)
    Session.commit()
    Session.refresh(u)
    assert access.has_role(u, "accountant")
    ra.expires_at = utcnow() - timedelta(minutes=1)
    Session.commit()
    Session.refresh(u)
    assert not access.has_role(u, "accountant")


def test_regional_preferences(app):
    from ytioune.services import identity, mailer
    import pytest
    from ytioune.utils import DomainError
    u = User(email="regional@test.local", state="active")
    Session.add(u)
    Session.flush()
    identity.set_regional(u, "en", "Europe/Paris", "fr,en")
    assert (u.language, u.timezone) == ("en", "Europe/Paris")
    with pytest.raises(DomainError):
        identity.set_regional(u, "xx", "UTC", "fr,en")
    assert mailer._template("reset", "en") == "emails/reset.en.html"
    assert mailer._template("reset", "wo") == "emails/reset.html"


def test_backup_requests(app):
    import pytest
    from ytioune.services import platform
    from ytioune.utils import DomainError
    with pytest.raises(DomainError):
        platform.request_action(None, "verify", "../../etc/passwd")
    platform.request_action(None, "backup")
    Session.commit()
    rows = Session.scalars(select(JobRun).where(JobRun.job == "backup_request")).all()
    assert len(rows) == 1 and rows[0].status == "pending"
    assert platform.overview()["archives"] == []


def test_accounting_replay(app):
    from ytioune.accounting.db import AccSession
    from ytioune.accounting.models import ProcessedEvent
    from ytioune.services import accounting_client
    from ytioune.services.common import emit
    ev = emit("test.unknown_event", "x1", amount="1")
    Session.commit()
    accounting_client.sync()
    accounting_client._local()
    row = AccSession.get(ProcessedEvent, ev.id)
    row.status, row.error = "error", "cause corrigée"
    AccSession.commit()
    assert accounting_client.call("replay", {"event_id": ev.id}, None)["event_id"] == ev.id
    accounting_client.sync()
    accounting_client._local()
    assert AccSession.get(ProcessedEvent, ev.id).status in ("ignored", "posted")
    AccSession.remove()


def test_signed_links_and_ygpu_client(app):
    secret = "x" * 40
    url = medialink.url("http://svc:8000", "/media/t", secret, "a/b.png", 60)
    exp, sig = url.split("exp=")[1].split("&sig=")
    assert medialink.check(secret, "a/b.png", exp, sig)
    assert not medialink.check(secret, "a/c.png", exp, sig)
    app.config.update(YGPU_ENABLED=False)
    assert not ygpu_client.enabled()
    import hashlib, hmac, time  # noqa: E401
    ts = str(int(time.time()))
    good = hmac.new(b"c" * 32, ts.encode() + b".{}", hashlib.sha256).hexdigest()
    assert ygpu_client.verify_callback("c" * 32, b"{}", ts, good)
    assert not ygpu_client.verify_callback("c" * 32, b"{}", str(int(time.time()) - 900), good)
