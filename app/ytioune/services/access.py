"""Rôles organisationnels, périmètres territoriaux et contrôle d'accès côté serveur (§3.1, §21).

Un rôle est toujours attaché à un périmètre (global, département, commune, quartier, point).
Les fonctions *_in_scope renvoient None quand l'utilisateur voit tout (périmètre global).
"""
from sqlalchemy import select

from ..db import Session
from ..models import Commune, Department, Merchant, Point, Quartier, RoleAssignment, User
from ..utils import Forbidden, utcnow

ROLES = {
    "owner": "Direction (propriétaire)",
    "accountant": "Comptable",
    "department_manager": "Gérant de département",
    "commune_manager": "Responsable de commune",
    "quartier_manager": "Responsable de quartier",
    "point_manager": "Responsable de point",
    "field_agent": "Agent de terrain",
}
ROLE_SCOPE = {
    "owner": "global", "accountant": "global", "department_manager": "department",
    "commune_manager": "commune", "quartier_manager": "quartier", "point_manager": "point",
    "field_agent": "quartier",
}
# Chaîne de création des acteurs (Bot Main, §3.3) : qui peut créer quel rôle.
CAN_CREATE = {
    "owner": ("department_manager", "commune_manager", "quartier_manager", "point_manager", "field_agent",
              "accountant", "owner"),
    "department_manager": ("commune_manager", "quartier_manager", "point_manager", "field_agent"),
    "commune_manager": ("quartier_manager", "point_manager", "field_agent"),
    "quartier_manager": ("point_manager", "field_agent"),
}
CATEGORIES = {"direct": "Client direct", "transformer": "Revendeur transformateur", "reseller": "Revendeur direct"}
MANAGERS = ("owner", "department_manager", "commune_manager", "quartier_manager")
# Achats, factures et stock du département : le gérant (et sa secrétaire), et le propriétaire qui peut tout faire
# lui-même tant qu'il n'a pas recruté. Les achats du gérant attendent l'accord du propriétaire (procurement).
SUPPLY_ROLES = ("owner", "department_manager")


def _live(r, now):
    return r.status == "active" and (r.expires_at is None or r.expires_at > now)


def _delegation_ok(r, now):
    """Rôle de secrétaire : valable tant que le responsable et son rôle source restent actifs."""
    if not r.delegate_of_id:
        return True
    boss = Session.get(User, r.delegate_of_id)
    if not boss or boss.state in ("disabled", "suspended", "closed"):
        return False
    if r.delegated_from_id:
        src = Session.get(RoleAssignment, r.delegated_from_id)
        return bool(src) and not src.delegate_of_id and src.user_id == boss.id and _live(src, now)
    return r.role == "owner" and bool(boss.is_owner)


def active_roles(user):
    if not user:
        return []
    now = utcnow()
    return [r for r in user.roles if _live(r, now) and _delegation_ok(r, now)]


def is_secretary(user):
    return bool(user) and any(r.delegate_of_id and r.status != "revoked" for r in user.roles)


def role_names(user):
    names = {r.role for r in active_roles(user)}
    if user is not None and (user.is_owner or getattr(user, "is_system", False)):
        # Compte système « dashwood » : visibilité de la direction, en lecture seule (sauf création du propriétaire,
        # voir ytioune.__init__._system_read_only).
        names.add("owner")
    return names


def has_role(user, *roles):
    return bool(role_names(user) & set(roles))


def is_global(user, *roles):
    """Périmètre global (direction, ou comptable si autorisé explicitement)."""
    if user is None:
        return False
    if user.is_owner or getattr(user, "is_system", False):
        return True
    allowed = set(roles) or {"owner"}
    return any(r.scope_type == "global" and r.role in allowed for r in active_roles(user))


def is_staff(user):
    return bool(role_names(user))


def require(condition, message="Accès refusé."):
    if not condition:
        raise Forbidden(message)


# ------------------------------------------------------------------ hiérarchie territoriale
def _points_of(scope_type, scope_id):
    q = select(Point.id)
    if scope_type == "point":
        return {scope_id}
    if scope_type == "quartier":
        q = q.where(Point.quartier_id == scope_id)
    elif scope_type == "commune":
        q = q.join(Quartier, Point.quartier_id == Quartier.id).where(Quartier.commune_id == scope_id)
    elif scope_type == "department":
        q = (q.join(Quartier, Point.quartier_id == Quartier.id).join(Commune, Quartier.commune_id == Commune.id)
             .where(Commune.department_id == scope_id))
    return set(Session.scalars(q))


def _quartiers_of(scope_type, scope_id):
    q = select(Quartier.id)
    if scope_type == "quartier":
        return {scope_id}
    if scope_type == "point":
        point = Session.get(Point, scope_id)
        return {point.quartier_id} if point else set()
    if scope_type == "commune":
        q = q.where(Quartier.commune_id == scope_id)
    elif scope_type == "department":
        q = q.join(Commune, Quartier.commune_id == Commune.id).where(Commune.department_id == scope_id)
    return set(Session.scalars(q))


def ancestors(scope_type, scope_id):
    """{'department': id, 'commune': id, 'quartier': id, 'point': id} pour un périmètre donné."""
    chain = {}
    if scope_type == "point":
        point = Session.get(Point, scope_id)
        if not point:
            return chain
        chain["point"] = point.id
        scope_type, scope_id = "quartier", point.quartier_id
    if scope_type == "quartier":
        q = Session.get(Quartier, scope_id)
        if not q:
            return chain
        chain["quartier"] = q.id
        scope_type, scope_id = "commune", q.commune_id
    if scope_type == "commune":
        c = Session.get(Commune, scope_id)
        if not c:
            return chain
        chain["commune"] = c.id
        scope_type, scope_id = "department", c.department_id
    if scope_type == "department":
        chain["department"] = scope_id
    return chain


def point_ids_in_scope(user, roles=None):
    """Points gérés par l'utilisateur (None = tous)."""
    if is_global(user):
        return None
    ids = set()
    for r in active_roles(user):
        if roles and r.role not in roles:
            continue
        if r.scope_type == "global":
            return None
        ids |= _points_of(r.scope_type, r.scope_id)
    return ids


def quartier_ids_in_scope(user, roles=None):
    if is_global(user):
        return None
    ids = set()
    for r in active_roles(user):
        if roles and r.role not in roles:
            continue
        if r.scope_type == "global":
            return None
        ids |= _quartiers_of(r.scope_type, r.scope_id)
    return ids


def department_ids_in_scope(user, roles=None):
    if is_global(user):
        return None
    ids = set()
    for r in active_roles(user):
        if roles and r.role not in roles:
            continue
        chain = ancestors(r.scope_type, r.scope_id)
        if chain.get("department"):
            ids.add(chain["department"])
    return ids


def in_scope(ids, value):
    return ids is None or value in ids


def scope_covers(user, scope_type, scope_id, roles=None):
    """L'un des rôles actifs de l'utilisateur couvre-t-il ce périmètre ?"""
    if is_global(user):
        return True
    target = ancestors(scope_type, scope_id)
    if scope_type == "global":
        return False
    for r in active_roles(user):
        if roles and r.role not in roles:
            continue
        if r.scope_type == "global" or target.get(r.scope_type) == r.scope_id:
            return True
    return False


def can_manage_point(user, point_id, roles=("owner", "department_manager", "commune_manager", "quartier_manager",
                                             "point_manager")):
    return scope_covers(user, "point", point_id, roles)


def require_point(user, point_id, roles=("owner", "department_manager", "commune_manager", "quartier_manager",
                                         "point_manager")):
    require(can_manage_point(user, point_id, roles), "Ce point de distribution n'est pas dans votre périmètre.")


def managed_points(user, roles=None):
    ids = point_ids_in_scope(user, roles)
    q = select(Point).where(Point.active.is_(True)).order_by(Point.name)
    if ids is not None:
        if not ids:
            return []
        q = q.where(Point.id.in_(ids))
    return Session.scalars(q).all()


def merchant_for(user):
    if not user:
        return None
    return Session.scalar(select(Merchant).where(Merchant.user_id == user.id, Merchant.status != "closed"))


def scope_label(scope_type, scope_id):
    model = {"department": Department, "commune": Commune, "quartier": Quartier, "point": Point}.get(scope_type)
    if not model:
        return "Toute l'organisation"
    obj = Session.get(model, scope_id)
    prefix = {"department": "Département", "commune": "Commune", "quartier": "Quartier", "point": "Point"}[scope_type]
    return f"{prefix} {obj.name}" if obj else prefix
