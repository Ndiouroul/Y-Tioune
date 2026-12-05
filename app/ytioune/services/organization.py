"""Service Organization : territoires, points de distribution, emplacements de stock (§2, §19.2)."""
import re
import unicodedata

from sqlalchemy import func, select

from ..db import Session
from ..models import Commune, Department, Point, Quartier, RoleAssignment, StockLocation, User
from ..utils import Conflict, DomainError, NotFound, clean_phone
from . import access
from .common import audit, emit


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


def create_department(actor, name):
    access.require(access.is_global(actor), "Seule la direction crée un département.")
    name = _name(name, "département")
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
    return dep


def create_commune(actor, department_id, name):
    dep = Session.get(Department, department_id)
    if not dep:
        raise NotFound("Département introuvable.")
    access.require(access.scope_covers(actor, "department", dep.id, ("owner", "department_manager")),
                   "Ce département n'est pas dans votre périmètre.")
    name = _name(name, "commune")
    if Session.scalar(select(Commune.id).where(Commune.department_id == dep.id, func.lower(Commune.name) == name.lower())):
        raise Conflict("Cette commune existe déjà.")
    com = Commune(department_id=dep.id, name=name, code=_code(name, Commune))
    Session.add(com)
    Session.flush()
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
    audit(actor, "quartier.created", "quartier", q.id, after={"name": name})
    emit("organization.quartier.created", q.id, commune_id=com.id, name=name)
    return q


def create_point(actor, quartier_id, form):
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
