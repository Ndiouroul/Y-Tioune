"""Comptes secrétaires : un responsable délègue ses tâches administratives (facturation, paperasse…).

- Le propriétaire, le gérant de département, le responsable de commune et le responsable de quartier peuvent
  créer un ou plusieurs comptes secrétaires, chacun rattaché à l'un de leurs rôles.
- Le responsable saisit l'email ; la secrétaire reçoit un lien, active son compte et complète son inscription.
- La secrétaire a les mêmes droits que son responsable sur ce rôle (rôle délégué) ; ils tombent dès que le
  responsable perd ce rôle ou que son compte est désactivé (access._delegation_ok).
- Une secrétaire ne crée ni secrétaire ni compte propriétaire (pas de délégation en cascade).
- Le propriétaire est avisé de chaque création et retrait.
"""
from sqlalchemy import select

from ..db import Session
from ..models import RoleAssignment, User
from ..utils import Conflict, DomainError, NotFound, clean_email, utcnow
from . import access, identity
from .common import audit, emit, notify, notify_owners

BOSS_ROLES = ("owner", "department_manager", "commune_manager", "quartier_manager")


def _label(role, scope_type, scope_id):
    return f"{access.ROLES.get(role, role)} — {access.scope_label(scope_type, scope_id)}"


def sources(user):
    """Rôles que l'utilisateur peut déléguer : [(clé, libellé)] ; clé 'owner' pour le propriétaire sans rôle."""
    if not user or getattr(user, "is_system", False) or access.is_secretary(user):
        return []
    out = []
    for r in access.active_roles(user):
        if r.role in BOSS_ROLES and not r.delegate_of_id:
            out.append((r.id, _label(r.role, r.scope_type, r.scope_id)))
    if user.is_owner and not any(r.role == "owner" for r in access.active_roles(user)):
        out.insert(0, ("owner", access.ROLES["owner"]))
    return out


def can_delegate(user):
    return bool(sources(user))


def create(actor, email, source_key, base_url):
    access.require(can_delegate(actor), "Seuls le propriétaire et les responsables (département, commune, "
                                        "quartier) créent des comptes secrétaires.")
    if source_key == "owner":
        access.require(actor.is_owner, "Accès refusé.")
        role, scope_type, scope_id, source_id = "owner", "global", None, None
    else:
        src = Session.get(RoleAssignment, source_key or "")
        access.require(src is not None and src.user_id == actor.id and not src.delegate_of_id
                       and src.role in BOSS_ROLES and src in access.active_roles(actor),
                       "Choisissez l'un de vos rôles.")
        role, scope_type, scope_id, source_id = src.role, src.scope_type, src.scope_id, src.id
    email = clean_email(email)
    user = identity.user_by_login(email)
    if user is not None:
        if user.id == actor.id:
            raise DomainError("Vous ne pouvez pas être votre propre secrétaire.")
        if user.is_owner or getattr(user, "is_system", False):
            raise Conflict("Ce compte ne peut pas devenir secrétaire.")
        if user.state in ("disabled", "closed", "suspended"):
            raise Conflict("Ce compte existe mais n'est pas actif : réactivez-le d'abord.")
        if any(r.delegate_of_id == actor.id and r.delegated_from_id == source_id and r.status != "revoked"
               for r in user.roles):
            raise Conflict("Cette personne est déjà votre secrétaire pour ce rôle.")
    created = user is None
    if created:
        user = User(email=email, state="pending_activation", created_by_id=actor.id)
        Session.add(user)
        Session.flush()
    ra = RoleAssignment(user_id=user.id, role=role, scope_type=scope_type, scope_id=scope_id, status="active",
                        granted_by_id=actor.id, validated_by_id=actor.id, delegate_of_id=actor.id,
                        delegated_from_id=source_id)
    Session.add(ra)
    Session.flush()
    Session.refresh(user)
    label = f"Secrétaire — {_label(role, scope_type, scope_id)}"
    if created:
        raw = identity._issue_token(user, "activation", actor)
        identity._send_activation(user, raw, base_url, label)
    else:
        notify(user.id, "account", f"Vous êtes secrétaire de {actor.display_name}", label, link="/gestion/")
    audit(actor, "secretary.created", "user", user.id, after={"role": role, "scope": scope_id, "boss": actor.id})
    emit("role.granted", user.id, user_id=user.id, role=role, scope_type=scope_type, scope_id=scope_id,
         delegate_of=actor.id)
    notify_owners(actor, "Compte secrétaire créé", f"{email} — {label}", link="/gestion/secretaires")
    return user, ra


def listing(user):
    """Secrétaires visibles : les siennes ; toutes pour le propriétaire (qui est avisé de tout)."""
    q = select(RoleAssignment).where(RoleAssignment.delegate_of_id.is_not(None)).order_by(
        RoleAssignment.started_at.desc())
    if not (user.is_owner or getattr(user, "is_system", False)):
        q = q.where(RoleAssignment.delegate_of_id == user.id)
    rows = []
    for r in Session.scalars(q):
        rows.append({"ra": r, "user": Session.get(User, r.user_id), "boss": Session.get(User, r.delegate_of_id),
                     "label": _label(r.role, r.scope_type, r.scope_id),
                     "effective": r in access.active_roles(Session.get(User, r.user_id))})
    return rows


def revoke(actor, assignment_id, reason=""):
    ra = Session.get(RoleAssignment, assignment_id or "")
    if ra is None or not ra.delegate_of_id:
        raise NotFound("Compte secrétaire introuvable.")
    access.require(ra.delegate_of_id == actor.id or (actor.is_owner and not access.is_secretary(actor)),
                   "Seul le responsable de cette secrétaire (ou le propriétaire) peut la retirer.")
    if ra.status == "revoked":
        raise DomainError("Déjà retirée.")
    ra.status, ra.ended_at = "revoked", utcnow()
    target = Session.get(User, ra.user_id)
    audit(actor, "secretary.revoked", "user", ra.user_id, before={"role": ra.role, "boss": ra.delegate_of_id},
          reason=reason)
    notify(ra.user_id, "account", "Accès de secrétaire retiré", _label(ra.role, ra.scope_type, ra.scope_id))
    notify_owners(actor, "Compte secrétaire retiré", f"{target.email if target else ''} — "
                  f"{_label(ra.role, ra.scope_type, ra.scope_id)}", link="/gestion/secretaires")
    return ra
