"""Service Merchant Management : commerçants, contrats, mises à disposition, déclarations, dettes,
confiance et plafonds (§12.3, §12.4, §13, §14, §19.9).

Régime A (credit_sale) : à l'acceptation, les marchandises sont vendues au commerçant → dette.
Régime B (consignment) : le commerçant ne doit que ce qu'il vend, consomme (ou perd, selon contrat).
Propriété, emplacement, quantités et dette sont toujours suivis séparément.
"""
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select

from ..db import Session, lock_row
from ..models import (Allocation, AllocationLine, AllocationRequest, LimitHistory, LimitIncreaseRequest, Merchant,
                      MerchantContract, MerchantDebt, MerchantDeclaration, Point, Quartier, StockLocation, User)
from ..utils import Conflict, DomainError, NotFound, money, qty, utcnow
from . import access, catalog, identity, inventory, organization
from .common import audit, emit, next_number, notify, notify_many

KINDS = {"reseller": "Revendeur direct", "transformer": "Revendeur transformateur"}
MAX_LIMIT = {"transformer": Decimal("1000000"), "reseller": Decimal("5000000")}  # §14.2
INCREMENT = Decimal("10000")  # §14.3
STREAK_FOR_INCREASE = 3
REGIMES = {"credit_sale": "Régime A — vente à crédit", "consignment": "Régime B — consignation"}
DECLARATION_KINDS = {"sale": "Vente", "consumption": "Consommation", "loss": "Perte", "return": "Retour"}
RECRUITERS = ("owner", "department_manager", "commune_manager", "quartier_manager")


# ------------------------------------------------------------------ accès
def get_by_id(merchant_id):
    m = Session.get(Merchant, merchant_id or "")
    if not m:
        raise NotFound("Commerçant introuvable.")
    return m


def can_view(user, m):
    return m.user_id == user.id or access.is_global(user, "owner", "accountant") or \
        access.scope_covers(user, "quartier", m.quartier_id, access.MANAGERS) or \
        (m.contact_point_id and access.can_manage_point(user, m.contact_point_id, ("point_manager",)))


def can_manage(user, m):
    return access.scope_covers(user, "quartier", m.quartier_id, RECRUITERS)


def get(merchant_id, user):
    m = get_by_id(merchant_id)
    access.require(can_view(user, m), "Commerçant hors de votre périmètre.")
    return m


def location(m):
    return Session.scalar(select(StockLocation).where(StockLocation.kind == "merchant", StockLocation.merchant_id == m.id))


def contract(m):
    return Session.scalar(select(MerchantContract).where(MerchantContract.merchant_id == m.id,
                                                         MerchantContract.status == "active"))


# ------------------------------------------------------------------ recrutement (§13.2)
def recruit(actor, form, base_url, document="", photo=None):
    quartier = Session.get(Quartier, form.get("quartier_id") or "")
    if not quartier:
        raise NotFound("Quartier introuvable.")
    access.require(access.scope_covers(actor, "quartier", quartier.id, RECRUITERS),
                   "Le recrutement revient au responsable du quartier.")
    kind = form.get("kind")
    if kind not in KINDS:
        raise DomainError("Type de commerçant invalide.")
    name = (form.get("business_name") or "").strip()[:160]
    if len(name) < 2:
        raise DomainError("Nom commercial invalide.")
    email = form.get("email")
    user = identity.user_by_login(email or "")
    if user is None:
        from ..utils import clean_email
        user = User(email=clean_email(email), state="pending_activation", commercial_category=kind,
                    created_by_id=actor.id)
        Session.add(user)
        Session.flush()
        raw = identity._issue_token(user, "activation", actor)
        identity._send_activation(user, raw, base_url, KINDS[kind])
    else:
        if Session.scalar(select(Merchant.id).where(Merchant.user_id == user.id, Merchant.status != "closed")):
            raise Conflict("Ce compte est déjà rattaché à un commerçant actif.")
        before = user.commercial_category
        user.commercial_category = kind
        audit(actor, "account.category_changed", "user", user.id, {"category": before}, {"category": kind})
    point_id = form.get("contact_point_id") or None
    if point_id:
        point = Session.get(Point, point_id)
        if not point or point.quartier_id != quartier.id:
            raise DomainError("Le point de contact doit appartenir au quartier.")
    m = Merchant(user_id=user.id, kind=kind, business_name=name, activity=(form.get("activity") or "")[:120],
                 address=(form.get("address") or "")[:255], quartier_id=quartier.id, contact_point_id=point_id,
                 created_by_id=actor.id)
    Session.add(m)
    Session.flush()
    Session.add(StockLocation(kind="merchant", name=f"Commerçant {name}", merchant_id=m.id,
                              department_id=quartier.commune.department_id))
    if photo is not None and getattr(photo, "filename", ""):
        from . import storage
        m.photo = storage.save_upload(photo, f"photos/merchants/{m.id}") or ""
    sign_contract(actor, m, form, document)
    audit(actor, "merchant.recruited", "merchant", m.id, after={"kind": kind, "name": name})
    emit("merchant.created", m.id, kind=kind, quartier_id=quartier.id)
    return m


def sign_contract(actor, m, form, document=""):
    """Conditions négociées individuellement : aucun palier initial universel (§13.3)."""
    access.require(can_manage(actor, m), "Seul le responsable de quartier négocie le contrat.")
    regime = form.get("regime")
    if regime not in REGIMES:
        raise DomainError("Régime contractuel invalide.")
    amount = money(form.get("initial_amount"))
    if amount <= 0:
        raise DomainError("Indiquez la valeur négociée des marchandises.")
    if amount > MAX_LIMIT[m.kind]:
        raise DomainError(f"Le plafond maximal pour un {KINDS[m.kind].lower()} est de {MAX_LIMIT[m.kind]:,.0f} FCFA."
                          .replace(",", " "))
    days = int(form.get("payment_terms_days") or 0)
    if not 1 <= days <= 90:
        raise DomainError("Délai de règlement invalide (1 à 90 jours).")
    current = contract(m)
    if current:
        if current.regime != regime and _open_exposure(m) > 0:
            raise DomainError("Changement de régime impossible tant que des marchandises ou dettes sont en cours.")
        current.status = "ended"
    c = MerchantContract(merchant_id=m.id, regime=regime, initial_amount=amount, payment_terms_days=days,
                         loss_policy="company" if form.get("loss_policy") == "company" else "merchant",
                         conditions=(form.get("conditions") or "").strip(), document=document or "",
                         signed_at=utcnow().date(), created_by_id=actor.id)
    Session.add(c)
    if m.current_limit != amount and not current:
        _set_limit(m, amount, actor, "Montant initial négocié")
    Session.flush()
    audit(actor, "merchant.contract_signed", "merchant", m.id, after={"regime": regime, "amount": amount})
    return c


def _set_limit(m, new, actor, reason):
    Session.add(LimitHistory(subject_type="merchant", subject_id=m.id, old_limit=m.current_limit or 0, new_limit=new,
                             reason=reason, actor_id=getattr(actor, "id", None)))
    m.current_limit = new


def set_status(actor, m, status, reason):
    access.require(can_manage(actor, m), "Accès refusé.")
    if status not in ("active", "suspended", "closed"):
        raise DomainError("Statut invalide.")
    if status == "closed" and _open_exposure(m) > 0:
        raise DomainError("Clôture impossible : marchandises ou dettes en cours.")
    old, m.status = m.status, status
    audit(actor, f"merchant.{status}", "merchant", m.id, {"status": old}, {"status": status}, reason)


# ------------------------------------------------------------------ exposition et plafond (§14.4)
def open_debt(m):
    return Decimal(Session.scalar(select(func.coalesce(func.sum(MerchantDebt.amount - MerchantDebt.paid_amount), 0))
                                  .where(MerchantDebt.merchant_id == m.id, MerchantDebt.status != "paid")) or 0)


def consigned_value(m):
    """Valeur (tarif commerçant) des marchandises en consignation encore détenues."""
    loc = location(m)
    c = contract(m)
    if not loc or not c or c.regime != "consignment":
        return Decimal("0")
    total = Decimal("0")
    for bal in inventory.balances(loc.id, only_positive=True):
        total += bal.quantity * _unit_price(bal.product, m)
    return money(total)


def in_transit_value(m):
    return Decimal(Session.scalar(select(func.coalesce(func.sum(Allocation.value), 0)).where(
        Allocation.merchant_id == m.id, Allocation.status == "in_transit")) or 0)


def _open_exposure(m):
    return open_debt(m) + consigned_value(m) + in_transit_value(m)


def available_limit(m):
    return money(m.current_limit - _open_exposure(m))


def _unit_price(product, m):
    """Prix par unité de stock au tarif de la catégorie du commerçant."""
    return (product.price_for(m.kind) / product.sale_factor).quantize(Decimal("0.0001"))


# ------------------------------------------------------------------ demandes et mises à disposition (§13.3, §13.4)
def request_allocation(actor, m, items, note=""):
    """Le commerçant exprime son besoin ; le responsable de point le transmet (§13.3)."""
    is_owner = m.user_id == actor.id
    access.require(is_owner or (m.contact_point_id and access.can_manage_point(actor, m.contact_point_id)) or
                   can_manage(actor, m), "Demande non autorisée.")
    clean = []
    for product_id, quantity in items:
        product = catalog.get(product_id)
        clean.append({"product_id": product.id, "name": product.name, "quantity": str(qty(quantity))})
    if not clean:
        raise DomainError("Indiquez au moins un produit.")
    req = AllocationRequest(merchant_id=m.id, items=clean, note=(note or "")[:2000],
                            transmitted_by_id=None if is_owner else actor.id)
    Session.add(req)
    Session.flush()
    managers = [u.id for u in organization.quartier_managers(m.quartier_id)]
    notify_many(managers, "merchant", f"Demande de marchandises — {m.business_name}",
                ", ".join(f"{i['name']} × {i['quantity']}" for i in clean[:5]), link=f"/gestion/commercants/{m.id}")
    return req


def decide_request(actor, req, approve, items=None, note=""):
    m = req.merchant
    access.require(can_manage(actor, m), "La validation revient au responsable du quartier.")
    if req.status != "pending":
        raise DomainError("Demande déjà traitée.")
    req.status = "approved" if approve else "rejected"
    req.reviewed_by_id, req.reviewed_at, req.decision_note = actor.id, utcnow(), (note or "")[:2000]
    allocation = None
    if approve:
        lines = items if items is not None else [(i["product_id"], i["quantity"]) for i in req.items]
        allocation = allocate(actor, m, lines, request=req)
    notify(m.user_id, "merchant", f"Demande {'validée' if approve else 'refusée'}", note or "")
    return allocation


def allocate(actor, m, items, request=None):
    """Mise à disposition depuis le stock du quartier : contrôle du plafond avant expédition."""
    access.require(can_manage(actor, m), "La mise à disposition revient au responsable du quartier.")
    if m.status != "active":
        raise DomainError("Commerçant non actif.")
    c = contract(m)
    if not c:
        raise DomainError("Aucun contrat actif : signez d'abord les conditions.")
    source = organization.quartier_location(m.quartier_id)  # chaîne verticale : le quartier sert ses commerçants
    if source is None:
        raise DomainError("Aucun stock de quartier pour ce commerçant.")
    dest = location(m)
    transit = organization.transit_location(source.department_id)
    value, cost_value, lines = Decimal("0"), Decimal("0"), []
    for product_id, quantity in items:
        product = catalog.get(product_id)
        quantity = qty(quantity)
        price = _unit_price(product, m)
        if price <= 0:
            raise DomainError(f"Tarif {KINDS[m.kind].lower()} non défini pour « {product.name} ».")
        lines.append((product, quantity, price))
        value += quantity * price
    value = money(value)
    if value <= 0:
        raise DomainError("Mise à disposition vide.")
    if value > available_limit(m):
        raise DomainError(f"Plafond dépassé : disponible {available_limit(m)} FCFA, demandé {value} FCFA.")
    alloc = Allocation(number=next_number("MAD"), merchant_id=m.id, contract_id=c.id,
                       request_id=getattr(request, "id", None), regime=c.regime, value=value, created_by_id=actor.id)
    Session.add(alloc)
    Session.flush()
    for product, quantity, price in lines:
        mv = inventory.move(product, quantity, "allocation", actor, source=source, destination=transit,
                            reference=("allocation", alloc.id))
        Session.add(AllocationLine(allocation_id=alloc.id, product_id=product.id, quantity=quantity, unit_price=price,
                                   unit_cost=mv.unit_cost))
        cost_value += quantity * Decimal(mv.unit_cost)
    alloc.cost_value = money(cost_value)
    emit("stock.transferred", alloc.id, phase="shipped", value=alloc.cost_value, from_kind="central", to_kind="transit",
         dims=organization.dims_for_location(dest), number=alloc.number)
    notify(m.user_id, "merchant", f"Marchandises en route — {alloc.number}",
           f"Valeur {value} FCFA ({REGIMES[c.regime]}). Confirmez la réception dans votre espace.",
           link=f"/commerce/mises-a-disposition/{alloc.id}")
    audit(actor, "merchant.allocation_shipped", "merchant", m.id, after={"allocation": alloc.id, "value": value})
    return alloc


def accept_allocation(actor, alloc):
    """Acceptation par le commerçant (ou son responsable de quartier, en sa présence)."""
    alloc = Session.scalar(lock_row(select(Allocation).where(Allocation.id == alloc.id)))
    m = alloc.merchant
    access.require(m.user_id == actor.id or can_manage(actor, m), "Acceptation non autorisée.")
    if alloc.status != "in_transit":
        raise DomainError("Cette mise à disposition a déjà été traitée.")
    transit = organization.transit_location(m.quartier.commune.department_id)
    dest = location(m)
    for line in alloc.lines:
        inventory.move(line.product, line.quantity, "allocation", actor, source=transit, destination=dest,
                       unit_cost=line.unit_cost, reference=("allocation", alloc.id))
    alloc.status, alloc.accepted_at = "accepted", utcnow()
    c = Session.get(MerchantContract, alloc.contract_id)
    dims = organization.dims_for_location(dest)
    if alloc.regime == "credit_sale":
        _debt(m, "allocation", alloc.id, alloc.value, c.payment_terms_days)
    emit("merchant.allocation.accepted", alloc.id, regime=alloc.regime, value=alloc.value, cost=alloc.cost_value,
         number=alloc.number, dims=dims)
    audit(actor, "merchant.allocation_accepted", "merchant", m.id, after={"allocation": alloc.id})
    return alloc


def _debt(m, origin_type, origin_id, amount, days):
    debt = MerchantDebt(merchant_id=m.id, origin_type=origin_type, origin_id=origin_id, amount=money(amount),
                        due_at=utcnow() + timedelta(days=days))
    Session.add(debt)
    return debt


# ------------------------------------------------------------------ déclarations (§12.3, §12.4)
def declare(actor, m, kind, product_id, quantity, unit_price=None, note="", idempotency_key=None):
    """Vente, consommation, perte ou retour déclarés par le commerçant. Quantités en unité de stock."""
    access.require(m.user_id == actor.id or can_manage(actor, m), "Déclaration non autorisée.")
    if kind not in DECLARATION_KINDS:
        raise DomainError("Type de déclaration invalide.")
    if kind == "consumption" and m.kind != "transformer":
        raise DomainError("La consommation professionnelle concerne les transformateurs.")
    if idempotency_key:
        prev = Session.scalar(select(MerchantDeclaration).where(MerchantDeclaration.idempotency_key == idempotency_key))
        if prev:
            return prev
    c = contract(m)
    if not c:
        raise DomainError("Aucun contrat actif.")
    product = catalog.get(product_id)
    quantity = qty(quantity)
    loc = location(m)
    dims = {**organization.dims_for_location(loc), "product_id": product.id}
    price = _unit_price(product, m)
    due = Decimal("0")
    mv_kind = {"sale": "sale", "consumption": "consumption", "loss": "loss", "return": "return"}[kind]
    if kind == "return":
        if c.regime == "credit_sale":
            raise DomainError("Sous le régime A, un retour est un avoir commercial à valider par la direction.")
        target = organization.quartier_location(m.quartier_id) or organization.central_location(loc.department_id)
        mv = inventory.move(product, quantity, "return", actor, source=loc, destination=target,
                            reference=("merchant", m.id), reason=note)
        emit("stock.transferred", mv.id, phase="returned", value=money(quantity * Decimal(mv.unit_cost)),
             from_kind="merchant", to_kind=target.kind, dims=dims)
    else:
        mv = inventory.move(product, quantity, mv_kind, actor, source=loc, reference=("merchant", m.id), reason=note)
        cost = money(quantity * Decimal(mv.unit_cost))
        if c.regime == "consignment":
            if kind in ("sale", "consumption") or (kind == "loss" and c.loss_policy == "merchant"):
                due = money(quantity * price)
                emit("merchant.consignment.consumed", mv.id, kind=kind, amount=due, cost=cost, dims=dims)
            else:
                emit("stock.adjusted", mv.id, kind="loss", location_kind="merchant", value=-cost, dims=dims,
                     reason=f"Perte déclarée par {m.business_name}")
    decl = MerchantDeclaration(merchant_id=m.id, kind=kind, product_id=product.id, quantity=quantity,
                               unit_price=money(unit_price) if unit_price not in (None, "") else Decimal("0"),
                               amount_due=due, note=(note or "")[:255], idempotency_key=idempotency_key,
                               created_by_id=actor.id)
    Session.add(decl)
    Session.flush()
    if due > 0:
        _debt(m, "declaration", decl.id, due, c.payment_terms_days)
    emit(f"merchant.{kind}.declared", decl.id, merchant_id=m.id, quantity=quantity, amount_due=due)
    return decl


# ------------------------------------------------------------------ règlements et confiance (§14.3)
def record_repayment(actor, m, amount, method, transaction_ref="", proof=""):
    from . import payments
    access.require(can_manage(actor, m) or (m.contact_point_id and access.can_manage_point(actor, m.contact_point_id)),
                   "Encaissement non autorisé.")
    amount = money(amount)
    if amount <= 0 or amount > open_debt(m):
        raise DomainError(f"Montant invalide : dette ouverte {open_debt(m)} FCFA.")
    if method not in ("cash", "wave", "orange_money"):
        raise DomainError("Moyen de paiement invalide.")
    point_id = m.contact_point_id
    return payments.create(actor, "merchant_repayment", amount, method, point_id=point_id, merchant_id=m.id,
                           payer_id=m.user_id, transaction_ref=transaction_ref, proof=proof)


def apply_repayment(payment):
    """Affecte un paiement confirmé aux dettes les plus anciennes ; met à jour la série de ponctualité."""
    m = Session.scalar(lock_row(select(Merchant).where(Merchant.id == payment.merchant_id)))
    remaining = Decimal(payment.amount)
    debts = Session.scalars(select(MerchantDebt).where(MerchantDebt.merchant_id == m.id, MerchantDebt.status != "paid")
                            .order_by(MerchantDebt.due_at)).all()
    now = utcnow()
    for debt in debts:
        if remaining <= 0:
            break
        part = min(remaining, debt.remaining)
        debt.paid_amount += part
        remaining -= part
        if debt.remaining <= 0:
            debt.status, debt.paid_at = "paid", now
            debt.on_time = now <= debt.due_at
            m.on_time_streak = m.on_time_streak + 1 if debt.on_time else 0
    if m.on_time_streak >= STREAK_FOR_INCREASE:
        notify(m.user_id, "merchant", "Vous êtes éligible à une augmentation de plafond",
               "Trois règlements consécutifs complets et dans les délais.", link="/commerce/",
               dedup_key=f"merchant-eligible:{m.id}:{m.current_limit}")


def request_increase(actor, m):
    access.require(m.user_id == actor.id, "Seul le commerçant demande une augmentation.")
    if m.on_time_streak < STREAK_FOR_INCREASE:
        raise DomainError("Trois règlements consécutifs, complets et dans les délais sont nécessaires.")
    if m.current_limit + INCREMENT > MAX_LIMIT[m.kind]:
        raise DomainError("Plafond maximal de votre catégorie atteint.")
    if Session.scalar(select(LimitIncreaseRequest.id).where(LimitIncreaseRequest.subject_type == "merchant",
                                                            LimitIncreaseRequest.subject_id == m.id,
                                                            LimitIncreaseRequest.status == "pending")):
        raise Conflict("Une demande est déjà en cours.")
    req = LimitIncreaseRequest(subject_type="merchant", subject_id=m.id, requested_by_id=actor.id)
    Session.add(req)
    notify_many([u.id for u in organization.quartier_managers(m.quartier_id)], "merchant",
                f"Demande d'augmentation — {m.business_name}", f"Plafond actuel {m.current_limit} FCFA",
                link=f"/gestion/commercants/{m.id}")
    return req


def decide_increase(actor, req, approve, note=""):
    m = get_by_id(req.subject_id)
    access.require(can_manage(actor, m), "Décision réservée au responsable habilité.")
    if req.status != "pending":
        raise DomainError("Demande déjà traitée.")
    if approve:
        if m.on_time_streak < STREAK_FOR_INCREASE:
            raise DomainError("La série de règlements conformes n'est plus valide.")
        new = min(m.current_limit + INCREMENT, MAX_LIMIT[m.kind])
        _set_limit(m, new, actor, note or "Augmentation après 3 règlements conformes")
        m.on_time_streak = 0  # le compteur repart de zéro (§14.3)
    req.status, req.reviewed_by_id, req.reviewed_at, req.note = ("approved" if approve else "rejected"), actor.id, \
        utcnow(), (note or "")[:255]
    notify(m.user_id, "merchant", f"Augmentation de plafond {'accordée' if approve else 'refusée'}",
           f"Plafond : {m.current_limit} FCFA. {note or ''}")
    audit(actor, "merchant.limit_decided", "merchant", m.id, after={"approved": approve, "limit": m.current_limit})
    return req


def mark_late_debts():
    """Tâche quotidienne : dettes échues → en retard ; la série de ponctualité est rompue."""
    now = utcnow()
    count = 0
    for debt in Session.scalars(select(MerchantDebt).where(MerchantDebt.status == "open", MerchantDebt.due_at < now)):
        debt.status = "late"
        m = Session.get(Merchant, debt.merchant_id)
        m.on_time_streak = 0
        notify(m.user_id, "merchant", "Règlement en retard", f"Dette de {debt.remaining} FCFA échue.",
               link="/commerce/", dedup_key=f"debt-late:{debt.id}")
        notify_many([u.id for u in organization.quartier_managers(m.quartier_id)], "merchant",
                    f"Retard de règlement — {m.business_name}", f"{debt.remaining} FCFA", dedup_key=f"debt-late-q:{debt.id}")
        count += 1
    return count


# ------------------------------------------------------------------ synthèse (§13.5, §13.6)
def summary(m):
    loc = location(m)
    received = sent_back = Decimal("0")
    by_kind = {k: Decimal("0") for k in DECLARATION_KINDS}
    for kind, total in Session.execute(select(MerchantDeclaration.kind, func.sum(MerchantDeclaration.quantity))
                                       .where(MerchantDeclaration.merchant_id == m.id)
                                       .group_by(MerchantDeclaration.kind)):
        by_kind[kind] = Decimal(total or 0)
    received = Decimal(Session.scalar(select(func.coalesce(func.sum(AllocationLine.quantity), 0))
                                      .join(Allocation, AllocationLine.allocation_id == Allocation.id)
                                      .where(Allocation.merchant_id == m.id, Allocation.status == "accepted")) or 0)
    sent_back = by_kind["return"]
    paid = Decimal(Session.scalar(select(func.coalesce(func.sum(MerchantDebt.paid_amount), 0))
                                  .where(MerchantDebt.merchant_id == m.id)) or 0)
    revenue = Decimal(Session.scalar(select(func.coalesce(func.sum(MerchantDeclaration.quantity *
                                                                    MerchantDeclaration.unit_price), 0))
                                     .where(MerchantDeclaration.merchant_id == m.id,
                                            MerchantDeclaration.kind == "sale")) or 0)
    return {"received_qty": received, "returned_qty": sent_back, "sold_qty": by_kind["sale"],
            "consumed_qty": by_kind["consumption"], "lost_qty": by_kind["loss"],
            "stock": inventory.balances(loc.id, only_positive=True) if loc else [],
            "open_debt": open_debt(m), "paid": money(paid), "revenue": money(revenue),
            "consigned_value": consigned_value(m), "available_limit": available_limit(m),
            "eligible": m.on_time_streak >= STREAK_FOR_INCREASE, "contract": contract(m)}


def debts(m):
    return Session.scalars(select(MerchantDebt).where(MerchantDebt.merchant_id == m.id)
                           .order_by(MerchantDebt.due_at.desc())).all()


def allocations(m):
    return Session.scalars(select(Allocation).where(Allocation.merchant_id == m.id)
                           .order_by(Allocation.created_at.desc())).all()


def declarations(m, limit=200):
    return Session.scalars(select(MerchantDeclaration).where(MerchantDeclaration.merchant_id == m.id)
                           .order_by(MerchantDeclaration.created_at.desc()).limit(limit)).all()


def pending_requests(user):
    reqs = Session.scalars(select(AllocationRequest).where(AllocationRequest.status == "pending")
                           .order_by(AllocationRequest.created_at)).all()
    return [r for r in reqs if can_manage(user, r.merchant)]


def for_user(user):
    q = select(Merchant).order_by(Merchant.business_name)
    ids = access.quartier_ids_in_scope(user, access.MANAGERS)
    items = Session.scalars(q).all()
    if access.is_global(user, "owner", "accountant") or ids is None:
        return items
    points = access.point_ids_in_scope(user, ("point_manager",)) or set()
    return [m for m in items if m.quartier_id in ids or m.contact_point_id in points]
