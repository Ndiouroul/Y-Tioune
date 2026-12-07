"""Service Organization : territoires, points de distribution, emplacements de stock (§2, §19.2)."""
import re
import unicodedata

from sqlalchemy import func, select

from ..db import Session
from ..socle import senegal
from ..models import Commune, Department, Point, Quartier, RoleAssignment, StockLocation, User
from ..utils import Conflict, DomainError, NotFound, clean_phone
from . import access
from .common import audit, emit


# Les 46 départements du Sénégal, par région : le propriétaire ouvre un département choisi dans cette liste.
# Référentiel national partagé (socle/senegal.py, mêmes noms que Y-Transit qui organise les livraisons).
SENEGAL_DEPARTMENTS = {r: tuple(deps) for r, deps in senegal.REGIONS.items()}


def _fold(value):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore")
                  .decode().lower())


def official_department(name):
    """Nom officiel correspondant (accents, casse et tirets ignorés), sinon None."""
    key = _fold(name)
    for deps in SENEGAL_DEPARTMENTS.values():
        for d in deps:
            if _fold(d) == key:
                return d
    return None


def available_departments():
    """Départements officiels pas encore ouverts : {région: [départements]}."""
    taken = {_fold(n) for n in Session.scalars(select(Department.name))}
    return {r: [d for d in deps if _fold(d) not in taken] for r, deps in SENEGAL_DEPARTMENTS.items()
            if any(_fold(d) not in taken for d in deps)}


def _code(name, model, length=4):
    base = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().upper()
    base = re.sub(r"[^A-Z0-9]", "", base)[:length] or "X"
    code, n = base, 1
    while Session.scalar(select(model.id).where(model.code == code)):
        n += 1
        code = f"{base}{n}"
    return code


def _name(value, label):
    name = (value or "").strip()
    if len(name) < 2:
        raise DomainError(f"Nom de {label} invalide.")
    return name[:120]


def create_department(actor, name, manager_email=None, base_url=""):
    """Le propriétaire ouvre un département (liste officielle du Sénégal) et peut lui associer son gérant."""
    access.require(access.is_global(actor), "Seule la direction ouvre un département.")
    official = official_department(name)
    if not official:
        raise DomainError("Choisissez un département de la liste officielle du Sénégal.")
    name = official
    if Session.scalar(select(Department.id).where(func.lower(Department.name) == name.lower())):
        raise Conflict("Ce département existe déjà.")
    dep = Department(name=name, code=_code(name, Department, 3))
    Session.add(dep)
    Session.flush()
    # Stock général du département et stock en transit (§8.1)
    Session.add(StockLocation(kind="central", name=f"Dépôt central — {name}", department_id=dep.id))
    Session.add(StockLocation(kind="transit", name=f"En transit — {name}", department_id=dep.id))
    audit(actor, "department.created", "department", dep.id, after={"name": name})
    emit("organization.department.created", dep.id, name=name)
    if (manager_email or "").strip():
        from . import identity
        identity.create_staff(actor, manager_email, "department_manager", dep.id, base_url)
    return dep


def create_commune(actor, department_id, name):
    dep = Session.get(Department, department_id)
    if not dep:
        raise NotFound("Département introuvable.")
    access.require(access.scope_covers(actor, "department", dep.id, ("owner", "department_manager")),
                   "Ce département n'est pas dans votre périmètre.")
    name = _name(name, "commune")
    official = senegal.communes(dep.name)
    if official:  # département du référentiel national : commune officielle obligatoire (codes Y-Transit)
        match = next((n for n, _ in official if senegal.fold(n) == senegal.fold(name)), None)
        if not match:
            raise DomainError(f"« {name} » n'est pas une commune du département de {dep.name}.")
        name = match
    if Session.scalar(select(Commune.id).where(Commune.department_id == dep.id, func.lower(Commune.name) == name.lower())):
        raise Conflict("Cette commune existe déjà.")
    com = Commune(department_id=dep.id, name=name, code=_code(name, Commune))
    Session.add(com)
    Session.flush()
    Session.add(StockLocation(kind="commune", name=f"Stock commune — {name}", department_id=dep.id,
                              commune_id=com.id))
    audit(actor, "commune.created", "commune", com.id, after={"name": name})
    emit("organization.commune.created", com.id, department_id=dep.id, name=name)
    return com


def create_quartier(actor, commune_id, name):
    com = Session.get(Commune, commune_id)
    if not com:
        raise NotFound("Commune introuvable.")
    access.require(access.scope_covers(actor, "commune", com.id, ("owner", "department_manager", "commune_manager")),
                   "Cette commune n'est pas dans votre périmètre.")
    name = _name(name, "quartier")
    if Session.scalar(select(Quartier.id).where(Quartier.commune_id == com.id, func.lower(Quartier.name) == name.lower())):
        raise Conflict("Ce quartier existe déjà.")
    q = Quartier(commune_id=com.id, name=name, code=_code(name, Quartier))
    Session.add(q)
    Session.flush()
    Session.add(StockLocation(kind="quartier", name=f"Stock quartier — {name}", department_id=com.department_id,
                              commune_id=com.id, quartier_id=q.id))
    audit(actor, "quartier.created", "quartier", q.id, after={"name": name})
    emit("organization.quartier.created", q.id, commune_id=com.id, name=name)
    return q


def create_point(actor, quartier_id, form, photo=None):
    q = Session.get(Quartier, quartier_id)
    if not q:
        raise NotFound("Quartier introuvable.")
    access.require(access.scope_covers(actor, "quartier", q.id, access.MANAGERS),
                   "Ce quartier n'est pas dans votre périmètre.")
    name = _name(form.get("name"), "point")
    point = Point(quartier_id=q.id, name=name, code=f"PT-{_code(q.name, Quartier, 3)}-{_code(name, Point, 3)}"[:16],
                  address=(form.get("address") or "").strip()[:255], phone=clean_phone(form.get("phone")),
                  wave_account=clean_phone(form.get("wave_account")),
                  orange_money_account=clean_phone(form.get("orange_money_account")))
    Session.add(point)
    Session.flush()
    Session.add(StockLocation(kind="point", name=f"Point {name}", point_id=point.id,
                              department_id=q.commune.department_id))
    if photo is not None and getattr(photo, "filename", ""):
        from . import storage
        point.photo = storage.save_upload(photo, f"points/{point.id}") or ""
    audit(actor, "point.created", "point", point.id, after={"name": name, "quartier": q.id})
    emit("organization.point.created", point.id, quartier_id=q.id, name=name)
    return point


def update_point(actor, point, form):
    access.require_point(actor, point.id, access.MANAGERS)
    before = {"wave": point.wave_account, "om": point.orange_money_account, "active": point.active}
    point.name = _name(form.get("name") or point.name, "point")
    point.address = (form.get("address") or "").strip()[:255]
    point.phone = clean_phone(form.get("phone"))
    point.wave_account = clean_phone(form.get("wave_account"))
    point.orange_money_account = clean_phone(form.get("orange_money_account"))
    if "active" in form:
        point.active = form.get("active") == "1"
    audit(actor, "point.updated", "point", point.id, before,
          {"wave": point.wave_account, "om": point.orange_money_account, "active": point.active})


def tree(user):
    """Arborescence visible par l'utilisateur."""
    deps = Session.scalars(select(Department).order_by(Department.name)).all()
    dep_ids = access.department_ids_in_scope(user)
    return [d for d in deps if dep_ids is None or d.id in dep_ids]


def location_for_point(point_id):
    return Session.scalar(select(StockLocation).where(StockLocation.kind == "point", StockLocation.point_id == point_id))


def central_location(department_id):
    return Session.scalar(select(StockLocation).where(StockLocation.kind == "central",
                                                      StockLocation.department_id == department_id,
                                                      StockLocation.active.is_(True)))


def commune_location(commune_id):
    return Session.scalar(select(StockLocation).where(StockLocation.kind == "commune",
                                                      StockLocation.commune_id == commune_id))


def quartier_location(quartier_id):
    return Session.scalar(select(StockLocation).where(StockLocation.kind == "quartier",
                                                      StockLocation.quartier_id == quartier_id))


def parent_location(location):
    """Niveau supérieur dans la chaîne verticale : quartier → commune → département (dépôt central)."""
    if location.kind == "quartier":
        return commune_location(location.commune_id)
    if location.kind == "commune":
        return central_location(location.department_id)
    return None


def child_locations(location):
    """Niveaux ravitaillés : département → ses communes, commune → ses quartiers."""
    if location.kind == "central":
        q = select(StockLocation).where(StockLocation.kind == "commune",
                                        StockLocation.department_id == location.department_id)
    elif location.kind == "commune":
        q = select(StockLocation).where(StockLocation.kind == "quartier",
                                        StockLocation.commune_id == location.commune_id)
    else:
        return []
    return Session.scalars(q.where(StockLocation.active.is_(True)).order_by(StockLocation.name)).all()


def ensure_chain_locations():
    """Crée les stocks de commune et de quartier manquants (organisations antérieures à la chaîne verticale)."""
    created = 0
    for com in Session.scalars(select(Commune)):
        if commune_location(com.id) is None:
            Session.add(StockLocation(kind="commune", name=f"Stock commune — {com.name}",
                                      department_id=com.department_id, commune_id=com.id))
            created += 1
    for q in Session.scalars(select(Quartier)):
        if quartier_location(q.id) is None:
            Session.add(StockLocation(kind="quartier", name=f"Stock quartier — {q.name}",
                                      department_id=q.commune.department_id, commune_id=q.commune_id,
                                      quartier_id=q.id))
            created += 1
    Session.flush()
    return created


def transit_location(department_id):
    return Session.scalar(select(StockLocation).where(StockLocation.kind == "transit",
                                                      StockLocation.department_id == department_id))


def department_of_point(point):
    return point.quartier.commune.department_id


def point_managers(point_id):
    return Session.scalars(select(User).join(RoleAssignment, RoleAssignment.user_id == User.id).where(
        RoleAssignment.role == "point_manager", RoleAssignment.scope_id == point_id,
        RoleAssignment.status == "active", User.state == "active")).all()


def quartier_managers(quartier_id):
    return Session.scalars(select(User).join(RoleAssignment, RoleAssignment.user_id == User.id).where(
        RoleAssignment.role == "quartier_manager", RoleAssignment.scope_id == quartier_id,
        RoleAssignment.status == "active", User.state == "active")).all()


def dims_for_point(point):
    """Dimensions d'analyse transmises à la comptabilité (filtres §16.7)."""
    if not point:
        return {}
    q = point.quartier
    return {"point_id": point.id, "quartier_id": q.id, "commune_id": q.commune_id,
            "department_id": q.commune.department_id}


def dims_for_location(location):
    if location is None:
        return {}
    if location.point_id:
        return dims_for_point(location.point)
    dims = {"department_id": location.department_id} if location.department_id else {}
    if location.commune_id:
        dims["commune_id"] = location.commune_id
    if location.quartier_id:
        dims["quartier_id"] = location.quartier_id
    if location.merchant_id:
        from ..models import Merchant
        m = Session.get(Merchant, location.merchant_id)
        if m:
            dims.update({"merchant_id": m.id, "quartier_id": m.quartier_id, "commune_id": m.quartier.commune_id,
                         "department_id": m.quartier.commune.department_id})
    return dims


def accounting_kind(location):
    """Nature comptable d'un emplacement. Le stock d'un commerçant sous régime A (vente à crédit)
    lui appartient : il n'est plus valorisé dans les comptes de Y-Thioune (§13.4)."""
    if location is None:
        return ""
    if location.kind == "merchant":
        from ..models import MerchantContract
        contract = Session.scalar(select(MerchantContract).where(MerchantContract.merchant_id == location.merchant_id,
                                                                 MerchantContract.status == "active"))
        return "merchant_owned" if contract is None or contract.regime == "credit_sale" else "merchant"
    return location.kind
