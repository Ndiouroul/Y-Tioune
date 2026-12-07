"""Pages publiques : accueil, fiche produit (QR), facture (lien privé), médias, santé."""
import mimetypes

from flask import (Blueprint, Response, abort, current_app, g, make_response, redirect, render_template, request,
                   url_for)

from ..services import catalog, sales, storage

bp = Blueprint("public", __name__)


VISITED_COOKIE = "yt_visited"  # cookie fonctionnel : aucune donnée personnelle, seulement « déjà venu »


@bp.route("/")
def home():
    """Aiguillage : nouveau visiteur → présentation ; habitué → catalogue des produits."""
    if g.user:
        if g.user.state != "active":
            return redirect(url_for("account.profile"))
        return redirect(url_for("account.catalog_page"))
    if request.cookies.get(VISITED_COOKIE) == "1":
        return redirect(url_for("public.catalog"))
    return _landing()


@bp.route("/decouvrir")
def discover():
    """Présentation du service, toujours accessible (lien « Découvrir »)."""
    return _landing()


def _landing():
    from sqlalchemy import func, select

    from ..db import Session
    from ..models import Point, Product, Quartier
    active = Point.active.is_(True)
    stats = {
        "points": Session.scalar(select(func.count(Point.id)).where(active)) or 0,
        "quartiers": Session.scalar(select(func.count(func.distinct(Point.quartier_id))).where(active)) or 0,
        "products": Session.scalar(select(func.count(Product.id)).where(Product.archived.is_(False))) or 0,
    }
    # Zones desservies : noms de quartiers et communes uniquement (aucune donnée personnelle ni compte de paiement).
    zones = Session.scalars(select(Quartier).where(Quartier.id.in_(select(Point.quartier_id).where(active)))
                            .order_by(Quartier.name).limit(12)).all()
    resp = make_response(render_template("public/home.html", products=catalog.search(only_available=True, limit=8),
                                         stats=stats, zones=zones))
    resp.set_cookie(VISITED_COOKIE, "1", max_age=365 * 24 * 3600, httponly=True, samesite="Lax",
                    secure=bool(current_app.config.get("SESSION_COOKIE_SECURE")))
    return resp


@bp.route("/catalogue", endpoint="catalog")
def public_catalog():
    """Catalogue public (prix direct). Connecté, l'utilisateur est renvoyé vers son catalogue à son tarif."""
    if g.user and g.user.state == "active":
        return redirect(url_for("account.catalog_page", **request.args))
    q = (request.args.get("q") or "").strip()[:80]
    family = request.args.get("famille") or None
    return render_template("public/catalog.html", products=catalog.search(q, family, only_available=True),
                           families=catalog.families(), q=q, family=family)


@bp.route("/p/<qr_token>")
def product(qr_token):
    """Cible du QR code d'un produit : fiche lisible par tous, prix selon la catégorie si connecté."""
    p = catalog.find_by_code(qr_token)
    if not p:
        abort(404)
    price = catalog.price_for_user(p, g.user) if g.user else p.direct_price
    return render_template("public/product.html", p=p, price=price)


@bp.route("/p/<qr_token>/qr.svg")
def product_qr(qr_token):
    p = catalog.find_by_code(qr_token)
    if not p:
        abort(404)
    return Response(catalog.qr_svg(p), mimetype="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})


@bp.route("/scanner")
def scanner():
    code = (request.args.get("code") or "").strip()
    if code:
        p = catalog.find_by_code(code)
        if p:
            return redirect(url_for("public.product", qr_token=p.qr_token))
    return render_template("public/scanner.html", code=code, not_found=bool(code))


@bp.route("/facture/<token>")
def invoice(token):
    """Accessible par lien privé (jeton aléatoire de 32 caractères) envoyé au client."""
    inv = sales.invoice_by_token(token)
    return render_template("public/invoice.html", inv=inv, sale=inv.sale)


@bp.route("/media/t/<path:key>")
def media_signed(key):
    """Accès temporaire à UN fichier pour le serveur GPU (readme_cons §11.5) : lien signé, expirant, sans session.
    Couvre aussi les pièces privées (factures, contrats) : seul le détenteur du lien, valable 15 min, y accède."""
    from ..socle import medialink
    if ".." in key or not medialink.check(current_app.config["SECRET_KEY"], key, request.args.get("exp"),
                                          request.args.get("sig")):
        abort(404)
    data = storage.get_bytes(key)
    if data is None:
        abort(404)
    mime = mimetypes.guess_type(key)[0] or "application/octet-stream"
    return Response(data, mimetype=mime, headers={"Cache-Control": "private, no-store",
                                                  "X-Content-Type-Options": "nosniff",
                                                  "Content-Security-Policy": "default-src 'none'"})


@bp.route("/media/<path:key>")
def media(key):
    if not key.startswith(("products/", "points/")) or ".." in key:  # images publiques uniquement
        abort(404)
    data = storage.get_bytes(key)
    if data is None:
        abort(404)
    mime = mimetypes.guess_type(key)[0] or "application/octet-stream"
    if not mime.startswith("image/") or mime == "image/svg+xml":
        abort(404)
    return Response(data, mimetype=mime, headers={"Cache-Control": "public, max-age=86400",
                                                  "X-Content-Type-Options": "nosniff"})


@bp.route("/sante")
def health():
    from sqlalchemy import text
    from ..db import Session
    Session.execute(text("SELECT 1"))
    return {"status": "ok"}
