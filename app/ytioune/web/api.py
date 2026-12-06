"""API /api/v1 : webhooks de paiement signés, appels de Workshop Cloud, synchronisation locale.

Aucune route n'accepte le cookie de session : chaque appel s'authentifie par un secret propre
(signature HMAC du prestataire, jeton de service, jeton d'appareil).
"""
import hmac

from flask import Blueprint, abort, current_app, jsonify, request

from ..services import catalog, gpu, local, payments
from ..utils import DomainError
from .helpers import api_limiter, client_ip

bp = Blueprint("api", __name__, url_prefix="/api/v1")


def _bearer():
    return (request.headers.get("Authorization") or "").removeprefix("Bearer ").strip()


@bp.before_request
def _limit():
    api_limiter.check(f"{client_ip()}:{request.endpoint}")


@bp.get("/health")
def health():
    return {"ok": True}


@bp.post("/webhooks/<provider>")
def payment_webhook(provider):
    """Confirmation serveur à serveur Wave / Orange Money (en-tête X-Signature = HMAC-SHA256 du corps)."""
    body = request.get_data(cache=True)
    if not payments.verify_signature(provider, body, request.headers.get("X-Signature")):
        abort(401)
    data = request.get_json(silent=True) or {}
    try:
        pay = payments.webhook(provider, data)
    except DomainError as exc:
        return jsonify(ok=False, error=str(exc)), exc.status
    return jsonify(ok=True, payment=pay.reference, status=pay.status)


def _service_auth():
    token = current_app.config.get("SERVICE_TOKEN") or ""
    if not token or not hmac.compare_digest(_bearer(), token):
        abort(401)


@bp.get("/metrics")
def metrics():
    """Exposition Prometheus (readme_cons §27), jeton de service requis."""
    from flask import Response
    from sqlalchemy import func, select
    from ..db import Session
    from ..models import OutboxEvent
    from ..services import platform
    _service_auth()
    lines = [f"ytioune_outbox_events_total {Session.scalar(select(func.count()).select_from(OutboxEvent)) or 0}",
             "ytioune_outbox_unpublished "
             f"{Session.scalar(select(func.count()).select_from(OutboxEvent).where(OutboxEvent.published_at.is_(None))) or 0}"]
    return Response(platform.metrics(lines), mimetype="text/plain; version=0.0.4")


@bp.post("/gpu/contributions")
def gpu_contribution():
    """Workshop Cloud crédite une contribution reconnue (référence unique : rejouable sans doublon)."""
    _service_auth()
    data = request.get_json(silent=True) or {}
    entry, created = gpu.credit_contribution(str(data.get("reference") or ""), data.get("user_id"),
                                             data.get("amount"), {"task": str(data.get("task") or "")[:80]})
    return jsonify(ok=True, created=created, entry=entry.id), 201 if created else 200


@bp.get("/local/snapshot")
def local_snapshot():
    dev, user = local.authenticate(_bearer())
    return jsonify(local.snapshot(dev, user))


@bp.post("/local/sync")
def local_sync():
    dev, user = local.authenticate(_bearer())
    data = request.get_json(silent=True) or {}
    batch = local.sync(dev, user, str(data.get("batch_key") or ""), data.get("operations"))
    return jsonify(ok=True, batch=batch.batch_key.split(":", 1)[-1], received=batch.received, applied=batch.applied,
                   rejected=batch.rejected)


@bp.get("/products/lookup")
def product_lookup():
    """Recherche par QR / code-barres pour les appareils locaux (prix direct uniquement)."""
    local.authenticate(_bearer())
    p = catalog.find_by_code(request.args.get("code"))
    if not p:
        return jsonify(ok=False), 404
    return jsonify(ok=True, id=p.id, name=p.name, sku=p.sku, direct_price=str(p.direct_price))
