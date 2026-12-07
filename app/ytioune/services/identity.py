"""Service Identity : comptes, Bot Main, activation par email, OTP téléphone, états (§3, §19.1).

Règles clés :
- pas d'inscription libre : un acteur habilité saisit uniquement l'email (et le rattachement) ;
- l'acteur créateur ne voit jamais le pseudonyme, le mot de passe ni le téléphone ;
- le téléphone n'est vérifié qu'après validation d'un code OTP ;
- l'état du compte est distinct de l'état du crédit.
"""
import hmac
import re
import secrets
from datetime import timedelta

from flask import current_app
from sqlalchemy import func, or_, select
from werkzeug.security import check_password_hash, generate_password_hash

from ..db import Session
from ..models import (AccountStateHistory, ActivationToken, Affiliation, PhoneVerification, Point, RoleAssignment,
                      User)
from ..utils import Conflict, DomainError, Forbidden, NotFound, clean_email, clean_phone, sha256, token, utcnow
from . import access, mailer
from .common import audit, emit, notify

STATES = {
    "pending_activation": "En attente d'activation",
    "active_incomplete": "Activé — profil incomplet",
    "active": "Opérationnel",
    "suspended": "Suspendu",
    "disabled": "Désactivé",
    "closed": "Clôturé",
}
LOGIN_STATES = ("active", "active_incomplete")
OTP_TTL = timedelta(minutes=10)
OTP_MAX_ATTEMPTS = 5
OTP_MAX_PER_HOUR = 5
PSEUDO_RE = re.compile(r"^[a-zA-Z0-9_.-]{3,30}$")


# ------------------------------------------------------------------ utilitaires
def _validate_password(pwd, pwd2):
    pwd = pwd or ""
    if len(pwd) < 8 or not re.search(r"[A-Za-z]", pwd) or not re.search(r"\d", pwd):
        raise DomainError("Le mot de passe doit contenir au moins 8 caractères, dont des lettres et des chiffres.")
    if pwd != pwd2:
        raise DomainError("Les deux mots de passe ne correspondent pas.")


def user_by_login(identifier):
    ident = (identifier or "").strip().lower()
    if not ident:
        return None
    return Session.scalar(select(User).where(or_(func.lower(User.email) == ident, func.lower(User.pseudo) == ident)))


def _issue_token(user, purpose, creator=None, hours=None):
    raw = token(32)
    hours = hours or (current_app.config.get("ACTIVATION_TTL_HOURS", 72) if purpose == "activation" else 2)
    for old in Session.scalars(select(ActivationToken).where(ActivationToken.user_id == user.id,
                                                             ActivationToken.purpose == purpose,
                                                             ActivationToken.used_at.is_(None))):
        old.used_at = utcnow()  # un seul lien valide à la fois
    Session.add(ActivationToken(user_id=user.id, purpose=purpose, token_hash=sha256(raw),
                                expires_at=utcnow() + timedelta(hours=hours), created_by_id=getattr(creator, "id", None)))
    return raw


def _get_token(raw, purpose):
    tok = Session.scalar(select(ActivationToken).where(ActivationToken.token_hash == sha256(raw or ""),
                                                       ActivationToken.purpose == purpose))
    if not tok or tok.used_at or tok.expires_at < utcnow():
        raise DomainError("Ce lien est invalide, déjà utilisé ou expiré. Demandez un nouveau lien.")
    return tok


def set_state(user, new_state, actor=None, reason=""):
    if new_state not in STATES:
        raise DomainError("État de compte inconnu.")
    if user.state == new_state:
        return
    Session.add(AccountStateHistory(user_id=user.id, old_state=user.state, new_state=new_state,
                                    actor_id=getattr(actor, "id", None), reason=reason[:500]))
    audit(actor, f"account.{new_state}", "user", user.id, {"state": user.state}, {"state": new_state}, reason)
    user.state, user.state_reason = new_state, reason
    emit(f"account.{'activated' if new_state == 'active' else new_state}", user.id, user_id=user.id, state=new_state)


def _send_activation(user, raw, base_url, role_label):
    link = f"{base_url}/activation/{raw}"
    mailer.send_email(user.email, "Activez votre compte Yessal-Gui", "activation", link=link, role=role_label,
                      text=f"Activez votre compte Yessal-Gui : {link}")


# ------------------------------------------------------------------ Bot Main : création d'acteurs
def create_customer(actor, email, point_id, base_url, category="direct"):
    """Création d'un client direct par un agent de terrain : email + point seulement (§3.2)."""
    access.require(access.has_role(actor, "field_agent", "quartier_manager", "owner") or access.is_global(actor),
                   "Seuls les agents de terrain et responsables habilités créent des clients.")
    point = Session.get(Point, point_id)
    if not point or not point.active:
        raise NotFound("Point de distribution introuvable.")
    access.require(access.scope_covers(actor, "point", point.id, ("field_agent", "quartier_manager", "owner")),
                   "Ce point n'est pas dans votre quartier.")
    email = clean_email(email)
    if user_by_login(email):
        raise Conflict("Un compte existe déjà avec cette adresse email.")
    user = User(email=email, state="pending_activation", commercial_category=category, created_by_id=actor.id)
    Session.add(user)
    Session.flush()
    affiliate(user, point, actor, reason="Rattachement initial", initial=True)
    raw = _issue_token(user, "activation", actor)
    _send_activation(user, raw, base_url, access.CATEGORIES.get(category, "Client"))
    audit(actor, "account.created", "user", user.id, after={"kind": "customer", "point": point.id})
    emit("account.created", user.id, user_id=user.id, kind="customer", point_id=point.id)
    return user


def create_staff(actor, email, role, scope_id, base_url, expires_at=None):
    """Création d'un acteur opérationnel (responsable, agent…) selon la chaîne autorisée (§3.3)."""
    if role not in access.ROLES:
        raise DomainError("Type d'acteur inconnu.")
    allowed = set()
    for name in access.role_names(actor):
        allowed |= set(access.CAN_CREATE.get(name, ()))
    access.require(role in allowed, "Vous n'êtes pas habilité à créer ce type d'acteur.")
    # Pas d'élévation par délégation : une secrétaire ne crée pas de compte propriétaire.
    access.require(not (role == "owner" and access.is_secretary(actor)),
                   "Un compte secrétaire ne peut pas créer de compte propriétaire.")
    scope_type = access.ROLE_SCOPE[role]
    if scope_type != "global":
        access.require(scope_id and access.scope_covers(actor, scope_type, scope_id),
                       "Ce périmètre ne fait pas partie du vôtre.")
    else:
        scope_id = None
    email = clean_email(email)
    user = user_by_login(email)
    if user and user.state in ("disabled", "closed", "suspended"):
        raise Conflict("Ce compte existe mais n'est pas actif : réactivez-le d'abord.")
    created = user is None
    if created:
        user = User(email=email, state="pending_activation", created_by_id=actor.id)
        Session.add(user)
        Session.flush()
    elif any(r.role == role and r.scope_id == scope_id and r.status != "revoked"
             and (r.expires_at is None or r.expires_at > utcnow()) for r in user.roles):
        raise Conflict("Cet acteur possède déjà ce rôle sur ce périmètre.")
    if expires_at is not None and expires_at <= utcnow():
        raise DomainError("La date d'expiration doit être dans le futur.")
    # Responsables de point et agents : validés par le responsable de quartier (§3.3, étape 12).
    needs_validation = role in ("point_manager", "field_agent") and not (
        access.is_global(actor) or access.scope_covers(actor, scope_type, scope_id, ("quartier_manager",)))
    ra = RoleAssignment(user_id=user.id, role=role, scope_type=scope_type, scope_id=scope_id,
                        status="pending_validation" if needs_validation else "active", granted_by_id=actor.id,
                        validated_by_id=None if needs_validation else actor.id, expires_at=expires_at)
    Session.add(ra)
    Session.flush()
    Session.refresh(user)
    if created:
        raw = _issue_token(user, "activation", actor)
        _send_activation(user, raw, base_url, access.ROLES[role])
    else:
        notify(user.id, "account", f"Nouveau rôle : {access.ROLES[role]}", access.scope_label(scope_type, scope_id),
               link="/gestion/")
    audit(actor, "role.granted", "user", user.id, after={"role": role, "scope": scope_id, "status": ra.status})
    emit("account.created" if created else "role.granted", user.id, user_id=user.id, role=role,
         scope_type=scope_type, scope_id=scope_id)
    return user, ra


def resend_activation(actor, user, base_url):
    if user.state != "pending_activation":
        raise DomainError("Ce compte est déjà activé.")
    access.require(user.created_by_id == actor.id or can_manage_user(actor, user), "Accès refusé.")
    raw = _issue_token(user, "activation", actor)
    _send_activation(user, raw, base_url, "Yessal-Gui")


RESEND_COOLDOWN = timedelta(minutes=2)


def _resend_if_pending(user, base_url):
    """Nouveau lien pour un compte encore en attente d'activation (lien expiré ou jamais reçu). Silencieux :
    rien n'indique à l'appelant si le compte existe ; au plus un envoi toutes les 2 minutes par compte."""
    if user is None or user.state != "pending_activation" or user.is_system:
        return False
    last = Session.scalar(select(func.max(ActivationToken.created_at)).where(ActivationToken.user_id == user.id,
                                                                            ActivationToken.purpose == "activation"))
    if last is not None and last > utcnow() - RESEND_COOLDOWN:
        return False
    raw = _issue_token(user, "activation")
    _send_activation(user, raw, base_url, "Yessal-Gui")
    audit(user, "account.activation_resent", "user", user.id, reason="Demande de nouveau lien par la personne")
    return True


def resend_from_token(raw, base_url):
    """Depuis un lien expiré (ou remplacé) : le nouveau lien part à l'adresse du compte, jamais ailleurs."""
    tok = Session.scalar(select(ActivationToken).where(ActivationToken.token_hash == sha256(raw or ""),
                                                       ActivationToken.purpose == "activation"))
    return _resend_if_pending(Session.get(User, tok.user_id) if tok else None, base_url)


def resend_by_email(email, base_url):
    """« Je n'ai pas reçu mon lien » : nouvel envoi si un compte en attente d'activation a cette adresse."""
    email = (email or "").strip().lower()
    if not email or "@" not in email:
        raise DomainError("Adresse email invalide.")
    user = Session.scalar(select(User).where(func.lower(User.email) == email))
    return _resend_if_pending(user, base_url)


# ------------------------------------------------------------------ activation par la personne elle-même
def get_activation(raw):
    tok = _get_token(raw, "activation")
    user = Session.get(User, tok.user_id)
    if not user or user.state != "pending_activation":
        raise DomainError("Ce compte est déjà activé.")
    return tok, user


def activate(raw, pseudo, password, password2):
    tok, user = get_activation(raw)
    pseudo = (pseudo or "").strip()
    if not PSEUDO_RE.match(pseudo):
        raise DomainError("Le pseudonyme doit contenir 3 à 30 caractères (lettres, chiffres, . _ -).")
    if Session.scalar(select(User.id).where(func.lower(User.pseudo) == pseudo.lower())):
        raise Conflict("Ce pseudonyme est déjà utilisé.")
    _validate_password(password, password2)
    user.pseudo, user.password_hash = pseudo, generate_password_hash(password)
    user.email_verified_at = utcnow()
    tok.used_at = utcnow()
    set_state(user, "active_incomplete", user, "Activation par lien email")
    return user


def complete_profile(user, form, photo=None):
    first, last = (form.get("first_name") or "").strip(), (form.get("last_name") or "").strip()
    if not first or not last:
        raise DomainError("Le prénom et le nom sont obligatoires.")
    phone = clean_phone(form.get("phone"), required=True)
    if phone != user.phone:
        user.phone_verified_at = None  # un nouveau numéro doit être vérifié
    user.first_name, user.last_name, user.phone = first[:80], last[:80], phone
    user.address = (form.get("address") or "").strip()[:255]
    if photo is not None and getattr(photo, "filename", ""):
        from . import storage
        user.photo = storage.save_upload(photo, f"photos/users/{user.id}") or user.photo
    if not user.photo:
        raise DomainError("Ajoutez une photo de profil.")
    _maybe_operational(user)


def _maybe_operational(user):
    # Photo de profil et téléphone obligatoires ; la vérification du téléphone est facultative (plus tard).
    if user.state == "active_incomplete" and user.first_name and user.last_name and user.phone and user.photo:
        set_state(user, "active", user, "Profil complet")
        notify(user.id, "account", "Votre compte est opérationnel", "Bienvenue sur Yessal-Gui.", link="/")


def activate_complete_profiles():
    """Bootstrap (idempotent) : comptes « profil incomplet » dont le profil est complet → opérationnels
    (la vérification du téléphone n'est plus exigée pour être opérationnel)."""
    users = Session.scalars(select(User).where(User.state == "active_incomplete", User.is_system.is_(False))).all()
    count = 0
    for user in users:
        if user.password_hash:
            before = user.state
            _maybe_operational(user)
            count += user.state != before
    return count


def _otp_hash(verification_id, code):
    key = current_app.config["SECRET_KEY"].encode()
    return hmac.new(key, f"{verification_id}:{code}".encode(), "sha256").hexdigest()


def start_phone_verification(user):
    """Envoie un code OTP (6 chiffres, 10 min, 5 essais, 5 envois par heure)."""
    if not user.phone:
        raise DomainError("Renseignez d'abord votre numéro de téléphone.")
    recent = Session.scalar(select(func.count()).select_from(PhoneVerification).where(
        PhoneVerification.user_id == user.id, PhoneVerification.created_at > utcnow() - timedelta(hours=1))) or 0
    if recent >= OTP_MAX_PER_HOUR:
        raise DomainError("Trop de codes demandés. Réessayez dans une heure.")
    for old in Session.scalars(select(PhoneVerification).where(PhoneVerification.user_id == user.id,
                                                               PhoneVerification.status == "pending")):
        old.status = "expired"
    code = f"{secrets.randbelow(1_000_000):06d}"
    pv = PhoneVerification(user_id=user.id, phone=user.phone, code_hash="", expires_at=utcnow() + OTP_TTL)
    Session.add(pv)
    Session.flush()
    pv.code_hash = _otp_hash(pv.id, code)
    pv.channel = _deliver_code(user, code)
    audit(user, "phone.verification_started", "user", user.id, after={"channel": pv.channel})
    return pv, code


def _deliver_code(user, code):
    """WhatsApp (canal principal), puis passerelle SMS, puis email (repli, désactivable : PHONE_OTP_EMAIL_FALLBACK).
    Retourne le canal utilisé ; sans aucun canal en production, l'envoi est refusé."""
    from ..socle import whatsapp
    cfg = current_app.config
    if cfg.get("TESTING"):
        return "dev"
    if whatsapp.send_code(cfg, user.phone, code):
        return "whatsapp"
    text = f"Yessal-Gui : votre code de vérification est {code}. Il expire dans 10 minutes."
    if mailer.send_sms(user.phone, text):
        return "sms"
    if cfg.get("PHONE_OTP_EMAIL_FALLBACK") and user.email and mailer.send_email(
            user.email, "Votre code de vérification", "notification", title="Votre code de vérification",
            body=f"Votre code de vérification du téléphone est {code}. Il expire dans 10 minutes.", text=text):
        return "email"
    if cfg.get("ENV") != "production":
        return "dev"  # développement : le code est visible dans le journal (mailer._dev_log)
    raise DomainError("Le code n'a pas pu être envoyé. Réessayez dans quelques minutes ou contactez votre point.")


def confirm_phone(user, code):
    pv = Session.scalar(select(PhoneVerification).where(PhoneVerification.user_id == user.id,
                                                        PhoneVerification.status == "pending")
                        .order_by(PhoneVerification.created_at.desc()))
    if not pv:
        raise DomainError("Aucune vérification en cours. Demandez un nouveau code.")
    if pv.expires_at < utcnow():
        pv.status = "expired"
        raise DomainError("Code expiré. Demandez un nouveau code.")
    if pv.phone != user.phone:
        pv.status = "expired"
        raise DomainError("Le numéro a changé depuis l'envoi du code. Demandez un nouveau code.")
    pv.attempts += 1
    if not hmac.compare_digest(pv.code_hash, _otp_hash(pv.id, (code or "").strip())):
        if pv.attempts >= OTP_MAX_ATTEMPTS:
            pv.status = "failed"
            raise DomainError("Trop d'essais. Demandez un nouveau code.")
        raise DomainError(f"Code incorrect ({OTP_MAX_ATTEMPTS - pv.attempts} essai(s) restant(s)).")
    pv.status, pv.verified_at = "verified", utcnow()
    user.phone_verified_at = utcnow()
    audit(user, "phone.verified", "user", user.id)
    _maybe_operational(user)
    return pv


# ------------------------------------------------------------------ connexion / mots de passe
def user_by_pseudo(pseudo):
    ident = (pseudo or "").strip().lower()
    return Session.scalar(select(User).where(func.lower(User.pseudo) == ident)) if ident else None


def authenticate(identifier, password):
    """Connexion par nom d'utilisateur (pseudo) uniquement ; l'email sert aux liens d'activation et de récupération."""
    user = user_by_pseudo(identifier)
    if not user or not user.password_hash or not check_password_hash(user.password_hash, password or ""):
        raise DomainError("Identifiants incorrects.")
    if user.state not in LOGIN_STATES:
        raise Forbidden(f"Connexion impossible : compte {STATES.get(user.state, user.state).lower()}.")
    user.last_seen_at = utcnow()
    return user


def request_password_reset(identifier, base_url):
    """Réponse identique que le compte existe ou non (pas d'énumération)."""
    user = user_by_login(identifier)
    if user and user.state in LOGIN_STATES:
        raw = _issue_token(user, "reset")
        link = f"{base_url}/mot-de-passe/reinitialiser/{raw}"
        mailer.send_email(user.email, "Réinitialisation de votre mot de passe", "reset", link=link,
                          text=f"Réinitialisez votre mot de passe : {link}")


def reset_password(raw, pwd, pwd2):
    tok = _get_token(raw, "reset")
    _validate_password(pwd, pwd2)
    user = Session.get(User, tok.user_id)
    user.password_hash = generate_password_hash(pwd)
    tok.used_at = utcnow()
    audit(user, "password.reset", "user", user.id)
    return user


def change_password(user, current, pwd, pwd2):
    if not check_password_hash(user.password_hash or "", current or ""):
        raise DomainError("Mot de passe actuel incorrect.")
    _validate_password(pwd, pwd2)
    user.password_hash = generate_password_hash(pwd)
    audit(user, "password.changed", "user", user.id)


# ------------------------------------------------------------------ gestion des comptes (activation / désactivation)
def can_manage_user(actor, target):
    """Le responsable de quartier gère les agents et responsables de point de son quartier (§2.1, §3.3)."""
    if actor.id == target.id or target.is_owner or getattr(target, "is_system", False):
        return False
    if access.is_global(actor):
        return True
    roles = access.active_roles(target) or [r for r in target.roles if r.status != "revoked"]
    if roles:
        managing = {"point_manager": ("quartier_manager", "commune_manager", "department_manager"),
                    "field_agent": ("quartier_manager", "commune_manager", "department_manager"),
                    "quartier_manager": ("commune_manager", "department_manager"),
                    "commune_manager": ("department_manager",)}
        return all(r.role in managing and access.scope_covers(actor, r.scope_type, r.scope_id, managing[r.role])
                   for r in roles)
    aff = current_affiliation(target)
    return bool(aff) and access.scope_covers(actor, "point", aff.point_id,
                                             ("quartier_manager", "commune_manager", "department_manager"))


def change_account_state(actor, target, new_state, reason):
    if new_state not in ("active", "disabled", "suspended"):
        raise DomainError("Action invalide.")
    access.require(can_manage_user(actor, target), "Ce compte n'est pas dans votre périmètre.")
    if not (reason or "").strip():
        raise DomainError("Indiquez le motif.")
    if new_state == "active":
        if target.state not in ("disabled", "suspended"):
            raise DomainError("Seul un compte désactivé ou suspendu peut être réactivé.")
        restored = "active" if target.first_name and target.last_name and target.phone and target.photo else (
            "active_incomplete" if target.password_hash else "pending_activation")
        set_state(target, restored, actor, reason)
    else:
        set_state(target, new_state, actor, reason)
    notify(target.id, "account", f"Votre compte : {STATES[target.state].lower()}", reason)


def validate_role(actor, assignment, approve=True):
    if assignment.status != "pending_validation":
        raise DomainError("Ce rôle n'est pas en attente de validation.")
    access.require(access.scope_covers(actor, assignment.scope_type, assignment.scope_id, ("quartier_manager",
                                                                                         "owner")),
                   "Seul le responsable de quartier concerné valide ce rôle.")
    assignment.status = "active" if approve else "revoked"
    assignment.validated_by_id = actor.id
    if not approve:
        assignment.ended_at = utcnow()
    audit(actor, "role.validated" if approve else "role.rejected", "user", assignment.user_id,
          after={"role": assignment.role, "scope": assignment.scope_id})
    notify(assignment.user_id, "account", f"Rôle {access.ROLES[assignment.role]} "
           f"{'validé' if approve else 'refusé'}", access.scope_label(assignment.scope_type, assignment.scope_id))


TIMEZONES = ("Africa/Dakar", "Africa/Abidjan", "Africa/Bamako", "Africa/Conakry", "Africa/Nouakchott",
             "Africa/Banjul", "Africa/Lagos", "Africa/Casablanca", "Europe/Paris", "Europe/London",
             "America/New_York", "UTC")


def set_regional(user, language, timezone, languages_config):
    """Langue et fuseau préférés (readme_cons §33) ; stockage interne toujours en UTC."""
    from ..socle import regional
    if language not in regional.available(languages_config):
        raise DomainError("Langue non disponible.")
    if timezone not in TIMEZONES:
        raise DomainError("Fuseau horaire non pris en charge.")
    before = {"language": user.language, "timezone": user.timezone}
    user.language, user.timezone = language, timezone
    audit(user, "account.regional_updated", "user", user.id, before=before,
          after={"language": language, "timezone": timezone})


def revoke_role(actor, assignment, reason):
    target = Session.get(User, assignment.user_id)
    access.require(can_manage_user(actor, target), "Ce rôle n'est pas dans votre périmètre.")
    assignment.status, assignment.ended_at = "revoked", utcnow()
    audit(actor, "role.revoked", "user", target.id, before={"role": assignment.role}, reason=reason)


# ------------------------------------------------------------------ affiliation des clients
def current_affiliation(user):
    return Session.scalar(select(Affiliation).where(Affiliation.customer_id == user.id, Affiliation.active.is_(True)))


def affiliate(customer, point, actor, reason="", initial=False):
    """Un seul point actif à la fois ; l'ancienne affiliation est clôturée, jamais supprimée."""
    current = current_affiliation(customer)
    if current and current.point_id == point.id:
        return current
    if current:
        access.require(initial is False and (access.is_global(actor) or access.scope_covers(
            actor, "point", point.id, ("quartier_manager", "commune_manager", "department_manager"))),
            "Changement de point non autorisé.")
        current.active, current.ended_at = False, utcnow()
    aff = Affiliation(customer_id=customer.id, point_id=point.id, active=True, initial=initial,
                      created_by_id=getattr(actor, "id", None), reason=reason[:255])
    Session.add(aff)
    Session.flush()
    audit(actor, "customer.affiliated", "user", customer.id,
          before={"point": current.point_id if current else None}, after={"point": point.id}, reason=reason)
    return aff


def affiliations(user):
    return Session.scalars(select(Affiliation).where(Affiliation.customer_id == user.id)
                           .order_by(Affiliation.started_at.desc())).all()


# ------------------------------------------------------------------ propriétaire initial
def ensure_system_account(cfg):
    """Bootstrap : compte de l'administrateur système « dashwood » (DASH_*), créé une seule fois. Il voit tout mais
    ne sert qu'à créer le compte propriétaire : aucun rôle métier (un ancien rôle de direction lui est retiré)."""
    from ..socle import sysaccount
    with sysaccount.creating():
        user = Session.scalar(select(User).where(User.is_system.is_(True)))
        if user is None:
            email, pseudo, pwd = cfg.get("OWNER_EMAIL"), cfg.get("OWNER_PSEUDO"), cfg.get("OWNER_PASSWORD")
            if not email or not pwd:
                return None
            user = Session.scalar(select(User).where(func.lower(User.email) == email.lower()))
            if user is None:
                names = (cfg.get("OWNER_NAME") or "Administrateur système").split(" ", 1)
                user = User(email=email.lower(), pseudo=pseudo or sysaccount.SYSTEM_PSEUDO,
                            password_hash=generate_password_hash(pwd), state="active", email_verified_at=utcnow(),
                            phone_verified_at=utcnow(), first_name=names[0],
                            last_name=names[1] if len(names) > 1 else "", phone=clean_phone(cfg.get("OWNER_PHONE")))
                Session.add(user)
                Session.flush()
            user = sysaccount.promote(Session, User, user)
        if user.is_owner:
            user.is_owner = False
        for ra in user.roles:
            if ra.status != "revoked":
                ra.status = "revoked"
        return user


def ensure_owner(cfg):
    """Compte de direction défini par DASH_* : promu seulement s'il possède l'email configuré."""
    email, pseudo, pwd = cfg.get("OWNER_EMAIL"), cfg.get("OWNER_PSEUDO"), cfg.get("OWNER_PASSWORD")
    if not email or not pseudo or not pwd:
        return None
    user = Session.scalar(select(User).where(func.lower(User.email) == email.lower()))
    if user:
        user.is_owner = True
        return user
    if Session.scalar(select(User.id).where(func.lower(User.pseudo) == pseudo.lower())):
        return None
    names = (cfg.get("OWNER_NAME") or "Direction").split(" ", 1)
    user = User(email=email.lower(), pseudo=pseudo, password_hash=generate_password_hash(pwd), is_owner=True,
                state="active", email_verified_at=utcnow(), phone_verified_at=utcnow(), first_name=names[0],
                last_name=names[1] if len(names) > 1 else "", phone=clean_phone(cfg.get("OWNER_PHONE")))
    Session.add(user)
    Session.flush()
    Session.add(RoleAssignment(user_id=user.id, role="owner", scope_type="global", status="active"))
    return user
