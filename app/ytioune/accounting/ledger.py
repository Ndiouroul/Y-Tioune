"""Grand livre de Y-Thioune (§16) : partie double, journal chaîné, contre-passations, clôtures signées.

Implémentation de référence alignée sur Y-Shops (readme_cons §5.1) :
- chaque écriture est équilibrée (débit = crédit) et porte l'empreinte de la précédente ;
- aucune suppression : une correction est une contre-passation liée à l'écriture d'origine ;
- clé d'idempotence = identifiant de l'événement source ;
- clôture journalière signée HMAC, contrôles, anomalies conservées et justifiées.
"""
import hashlib
import hmac
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text

from ..utils import DomainError, NotFound, canonical_json, money, sha256, utcnow
from .db import AccSession, is_postgres
from .models import Anomaly, Closure, Entry, Line

GENESIS = "0" * 64
settings = {"signing_key": "dev-only-change-me", "timezone": "Africa/Dakar"}

CHART = {
    "31": ("Stock — dépôts centraux", "asset"), "32": ("Stock — points de distribution", "asset"),
    "33": ("Stock — en consignation chez les commerçants", "asset"), "34": ("Stock — en transit", "asset"),
    "35": ("Stock — communes", "asset"), "36": ("Stock — quartiers", "asset"),
    "401": ("Fournisseurs", "liability"), "411": ("Clients", "asset"), "4111": ("Commerçants — créances", "asset"),
    "4112": ("Prêts aux clients directs", "asset"), "4671": ("Workshop Cloud — rémunération GPU mobilisée", "asset"),
    "4711": ("Avances à justifier", "asset"), "4712": ("Écarts de caisse à justifier", "asset"),
    "521": ("Banque", "asset"), "5211": ("Wave — comptes des points", "asset"),
    "5212": ("Orange Money — comptes des points", "asset"), "5215": ("Wave — compte société", "asset"),
    "5216": ("Orange Money — compte société", "asset"), "571": ("Caisses des points", "asset"),
    "5711": ("Caisse centrale", "asset"), "101": ("Capital / apports", "equity"),
    "603": ("Coût des marchandises vendues", "expense"), "62": ("Charges d'exploitation", "expense"),
    "658": ("Pertes, casses et démarques", "expense"), "701": ("Ventes de marchandises", "revenue"),
    "758": ("Gains d'inventaire", "revenue"),
}
TREASURY = {"cash": "571", "wave": "5211", "orange_money": "5212", "credit": "4112", "gpu_wallet": "4671"}
CENTRAL = {"cash": "5711", "wave": "5215", "orange_money": "5216"}
SOURCES = {"caisse_point": "571", "caisse_centrale": "5711", "banque": "521", "wave": "5215", "avance": "4711"}
STOCK = {"central": "31", "point": "32", "merchant": "33", "transit": "34", "commune": "35", "quartier": "36"}
DIM_KEYS = ("department_id", "commune_id", "quartier_id", "point_id", "merchant_id", "product_id", "supplier_id",
            "category")
LABELS = {
    "purchase.invoice.validated": "Facture d'achat", "supplier.payment.recorded": "Règlement fournisseur",
    "cash.advance.issued": "Avance à justifier", "cash.advance.returned": "Reliquat d'avance reversé",
    "expense.recorded": "Dépense", "stock.transferred": "Transfert de stock", "stock.adjusted": "Ajustement de stock",
    "sale.completed": "Vente", "sale.cancelled": "Annulation de vente", "payment.confirmed": "Paiement confirmé",
    "payment.refunded": "Remboursement", "merchant.allocation.accepted": "Mise à disposition commerçant",
    "merchant.consignment.consumed": "Consignation vendue / consommée", "cash.remitted": "Remise de caisse",
    "manual": "Écriture manuelle autorisée", "reversal": "Contre-passation",
}


def tz():
    return ZoneInfo(settings.get("timezone") or "Africa/Dakar")


def day_bounds(day):
    start = datetime.combine(day, time.min, tzinfo=tz()).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    return start, start + timedelta(days=1)


def local_today():
    return datetime.now(tz()).date()


# ------------------------------------------------------------------ règles d'imputation
def _d(account, amount):
    return (account, money(amount), Decimal("0"))


def _c(account, amount):
    return (account, Decimal("0"), money(amount))


def _pair(debit, credit, amount):
    amount = money(amount)
    if amount == 0 or debit is None or credit is None or debit == credit:
        return []
    if amount < 0:
        debit, credit, amount = credit, debit, -amount
    return [_d(debit, amount), _c(credit, amount)]


def rules(event_type, p):
    """Traduit un événement métier en lignes débit/crédit. [] = événement sans impact comptable."""
    amount = lambda k: Decimal(str(p.get(k) or 0))  # noqa: E731
    if event_type == "purchase.invoice.validated":
        return _pair("31", "401", amount("total"))
    if event_type == "supplier.payment.recorded":
        return _pair("401", SOURCES.get(p.get("source")), amount("amount"))
    if event_type == "cash.advance.issued":
        return _pair("4711", SOURCES.get(p.get("source")), amount("amount"))
    if event_type == "cash.advance.returned":
        return _pair(SOURCES.get(p.get("target")), "4711", amount("amount"))
    if event_type == "expense.recorded":
        return _pair("62", SOURCES.get(p.get("source")), amount("amount"))
    if event_type == "stock.transferred":
        return _pair(STOCK.get(p.get("to_kind")), STOCK.get(p.get("from_kind")), amount("value"))
    if event_type == "stock.adjusted":
        acc = STOCK.get(p.get("location_kind"))
        value = amount("value")
        return _pair("658", acc, -value) if value < 0 else _pair(acc, "758", value)
    if event_type in ("sale.completed", "sale.cancelled"):
        sign = 1 if event_type == "sale.completed" else -1
        return _pair("411", "701", sign * amount("total")) + \
            _pair("603", STOCK.get(p.get("location_kind") or "point"), sign * amount("cost"))
    if event_type in ("payment.confirmed", "payment.refunded"):
        sign = 1 if event_type == "payment.confirmed" else -1
        method, purpose = p.get("method"), p.get("purpose")
        counterpart = {"merchant_repayment": "4111", "credit_repayment": "4112"}.get(purpose, "411")
        return _pair(TREASURY.get(method), counterpart, sign * amount("amount"))
    if event_type == "merchant.allocation.accepted":
        if p.get("regime") == "credit_sale":
            return _pair("4111", "701", amount("value")) + _pair("603", "34", amount("cost"))
        return _pair("33", "34", amount("cost"))
    if event_type == "merchant.consignment.consumed":
        return _pair("4111", "701", amount("amount")) + _pair("603", "33", amount("cost"))
    if event_type == "cash.remitted":
        lines = []
        for method, received in (p.get("received") or {}).items():
            lines += _pair(CENTRAL.get(method), TREASURY.get(method), Decimal(received))
        for method, gap in (p.get("shortfall") or {}).items():
            lines += _pair("4712", TREASURY.get(method), Decimal(gap))
        return lines
    return []


# ------------------------------------------------------------------ journal chaîné
def _digest(entry, lines):
    body = {"seq": entry.seq, "event": entry.event_id, "type": entry.event_type, "label": entry.label,
            "amount": str(money(entry.amount)), "dims": entry.dims, "reverses": entry.reverses_seq,
            "actor": entry.actor, "justification": entry.justification,
            "occurred": entry.occurred_at.isoformat(timespec="seconds"),
            "lines": [[l.account, str(money(l.debit)), str(money(l.credit))] for l in lines]}
    return sha256(entry.prev_hash + canonical_json(body))


def _merge(lines):
    """Fusionne les lignes d'un même compte et sens (lisibilité, contrôle d'équilibre)."""
    merged = defaultdict(lambda: [Decimal("0"), Decimal("0")])
    for account, debit, credit in lines:
        if account not in CHART:
            raise DomainError(f"Compte inconnu : {account}")
        merged[account][0] += debit
        merged[account][1] += credit
    result = []
    for account, (debit, credit) in merged.items():
        net = debit - credit
        if net > 0:
            result.append((account, net, Decimal("0")))
        elif net < 0:
            result.append((account, Decimal("0"), -net))
    return result


def post(event_type, lines, dims=None, event_id=None, label=None, occurred_at=None, reverses_seq=None, actor="system",
         justification=""):
    """Ajoute une écriture équilibrée en fin de chaîne. Retourne (entrée, créée?)."""
    if event_id:
        existing = AccSession.scalar(select(Entry).where(Entry.event_id == event_id))
        if existing:
            return existing, False
    lines = _merge(lines)
    debit = sum((l[1] for l in lines), Decimal("0"))
    credit = sum((l[2] for l in lines), Decimal("0"))
    if debit != credit:
        raise DomainError("Écriture déséquilibrée : refusée.")
    if debit <= 0:
        raise DomainError("Écriture sans montant.")
    if is_postgres():
        AccSession.execute(text("SELECT pg_advisory_xact_lock(7340021)"))  # sérialise la fin de chaîne
    last = AccSession.scalar(select(Entry).order_by(Entry.seq.desc()).limit(1))
    now = utcnow().replace(microsecond=0)
    dims = {k: v for k, v in (dims or {}).items() if k in DIM_KEYS and v}
    entry = Entry(seq=(last.seq + 1) if last else 1, event_id=event_id, event_type=event_type,
                  label=(label or LABELS.get(event_type, event_type))[:200], amount=debit, dims=dims,
                  reverses_seq=reverses_seq, actor=actor or "system", justification=justification or "",
                  occurred_at=(occurred_at or now).replace(microsecond=0), created_at=now,
                  prev_hash=last.hash if last else GENESIS, hash="")
    objs = [Line(account=a, debit=d, credit=c, occurred_at=entry.occurred_at, **{k: dims.get(k) for k in DIM_KEYS})
            for a, d, c in lines]
    entry.hash = _digest(entry, objs)
    AccSession.add(entry)
    AccSession.flush()
    for obj in objs:
        obj.entry_seq = entry.seq
        AccSession.add(obj)
    AccSession.flush()
    AccSession.expire(entry, ["lines"])
    return entry, True


def verify_chain(upto_seq=None):
    problems = []
    q = select(Entry).order_by(Entry.seq)
    if upto_seq:
        q = q.where(Entry.seq <= upto_seq)
    prev, expected = GENESIS, 1
    for e in AccSession.scalars(q):
        if e.seq != expected:
            problems.append({"seq": e.seq, "problem": f"Séquence rompue (attendu {expected})."})
        if e.prev_hash != prev:
            problems.append({"seq": e.seq, "problem": "Chaînage rompu."})
        if _digest(e, e.lines) != e.hash:
            problems.append({"seq": e.seq, "problem": "Empreinte invalide : écriture modifiée."})
        if sum((l.debit for l in e.lines), Decimal("0")) != sum((l.credit for l in e.lines), Decimal("0")):
            problems.append({"seq": e.seq, "problem": "Écriture déséquilibrée."})
        prev, expected = e.hash, e.seq + 1
    return problems


def reverse(seq, actor, reason):
    """Contre-passation : écriture miroir liée à l'origine (jamais de suppression)."""
    original = AccSession.get(Entry, seq)
    if not original:
        raise NotFound("Écriture introuvable.")
    if AccSession.scalar(select(Entry.seq).where(Entry.reverses_seq == seq)):
        raise DomainError("Cette écriture a déjà été contre-passée.")
    if len((reason or "").strip()) < 10:
        raise DomainError("Justifiez la contre-passation.")
    lines = [(l.account, l.credit, l.debit) for l in original.lines]
    return post("reversal", lines, dims=original.dims, label=f"Contre-passation de l'écriture n°{seq}",
                reverses_seq=seq, actor=actor, justification=reason.strip())[0]


def manual_entry(actor, label, lines, dims, justification):
    """Écriture autorisée (corrige une anomalie) : comptes connus, équilibre, justification obligatoire."""
    if len((justification or "").strip()) < 10:
        raise DomainError("Justification obligatoire.")
    clean = []
    for account, debit, credit in lines:
        if account not in CHART:
            raise DomainError(f"Compte inconnu : {account}")
        clean.append((account, money(debit or 0), money(credit or 0)))
    return post("manual", clean, dims=dims, label=(label or "Écriture manuelle")[:200], actor=actor,
                justification=justification.strip())[0]


# ------------------------------------------------------------------ soldes et tableaux de bord (§16.7)
def _filtered(q, filters):
    for key in ("department_id", "commune_id", "quartier_id", "point_id", "merchant_id", "product_id"):
        if filters.get(key):
            q = q.where(getattr(Line, key) == filters[key])
    return q


def balances(since=None, until=None, filters=None):
    q = select(Line.account, func.coalesce(func.sum(Line.debit), 0), func.coalesce(func.sum(Line.credit), 0))
    if since:
        q = q.where(Line.occurred_at >= since)
    if until:
        q = q.where(Line.occurred_at < until)
    q = _filtered(q, filters or {})
    result = {acc: Decimal("0") for acc in CHART}
    for account, debit, credit in AccSession.execute(q.group_by(Line.account)):
        result[account] = money(Decimal(debit) - Decimal(credit))
    return result


def dashboard(start_day, end_day, filters=None):
    start, _ = day_bounds(start_day)
    _, end = day_bounds(end_day)
    period = balances(start, end, filters)
    position = balances(until=end, filters=filters)
    revenue = -period["701"]
    cogs = period["603"]
    gains = -period["758"]
    losses = period["658"]
    expenses = period["62"]
    by_day = defaultdict(lambda: Decimal("0"))
    q = select(Line.occurred_at, Line.credit, Line.debit).where(Line.account == "701", Line.occurred_at >= start,
                                                                Line.occurred_at < end)
    for occurred, credit, debit in AccSession.execute(_filtered(q, filters or {})):
        local = occurred.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz()).date()
        by_day[local] += Decimal(credit) - Decimal(debit)
    days, d = [], start_day
    while d <= end_day and len(days) < 370:
        days.append((d.isoformat(), str(money(by_day.get(d, 0)))))
        d += timedelta(days=1)
    s = lambda v: str(money(v))  # noqa: E731
    return {
        "period": {"start": start_day.isoformat(), "end": end_day.isoformat()},
        "revenue": s(revenue), "cogs": s(cogs), "gross_margin": s(revenue - cogs), "losses": s(losses),
        "inventory_gains": s(gains), "expenses": s(expenses), "net_result": s(revenue - cogs - losses + gains - expenses),
        "stock": {k: s(position[a]) for k, a in STOCK.items()},
        "stock_total": s(sum((position[a] for a in STOCK.values()), Decimal("0"))),
        "treasury": {a: [CHART[a][0], s(position[a])] for a in ("571", "5211", "5212", "5711", "5215", "5216", "521")},
        "receivables": {"411": s(position["411"]), "4111": s(position["4111"]), "4112": s(position["4112"]),
                        "4671": s(position["4671"])},
        "payables": {"401": s(-position["401"])},
        "advances": s(position["4711"]), "cash_gaps": s(position["4712"]),
        "days": days, "accounts": {a: [CHART[a][0], s(v)] for a, v in position.items() if v},
        "open_anomalies": AccSession.scalar(select(func.count()).select_from(Anomaly)
                                            .where(Anomaly.status == "open")) or 0,
    }


def journal(limit=200, before_seq=None, event_type=None, filters=None):
    q = select(Entry).order_by(Entry.seq.desc()).limit(min(int(limit or 200), 1000))
    if before_seq:
        q = q.where(Entry.seq < before_seq)
    if event_type:
        q = q.where(Entry.event_type == event_type)
    filters = {k: v for k, v in (filters or {}).items() if v and k in DIM_KEYS}
    if filters:
        sub = _filtered(select(Line.entry_seq), filters)
        q = q.where(Entry.seq.in_(sub))
    return [serialize(e) for e in AccSession.scalars(q)]


def serialize(e):
    return {"seq": e.seq, "type": e.event_type, "label": e.label, "amount": str(money(e.amount)), "dims": e.dims,
            "occurred_at": e.occurred_at.isoformat(), "reverses": e.reverses_seq, "actor": e.actor,
            "justification": e.justification, "hash": e.hash,
            "lines": [{"account": l.account, "label": CHART[l.account][0], "debit": str(money(l.debit)),
                       "credit": str(money(l.credit))} for l in e.lines]}


# ------------------------------------------------------------------ clôtures et anomalies
def _sign(payload):
    key = (settings.get("signing_key") or "").encode()
    return hmac.new(key, canonical_json(payload).encode(), hashlib.sha256).hexdigest()


def closure_payload(c):
    return {"day": c.day.isoformat(), "opening": c.opening, "movements": c.movements, "closing": c.closing,
            "entries": c.entries_count, "last_seq": c.last_seq, "chain": c.chain_hash, "status": c.status}


def verify_closure(c):
    return hmac.compare_digest(c.signature, _sign(closure_payload(c)))


def daily_close(day):
    existing = AccSession.get(Closure, day)
    if existing:
        return existing, False
    start, end = day_bounds(day)
    opening, movements, closing = balances(until=start), balances(start, end), balances(until=end)
    problems = [{"problem": f"Solde incohérent : {CHART[a][0]}"} for a in CHART
                if opening[a] + movements[a] != closing[a]]
    if sum(closing.values(), Decimal("0")) != 0:
        problems.append({"problem": "Balance générale déséquilibrée."})
    last = AccSession.scalar(select(Entry).where(Entry.created_at < end).order_by(Entry.seq.desc()).limit(1))
    if last:
        problems += verify_chain(last.seq)
    count = AccSession.scalar(select(func.count()).select_from(Entry).where(Entry.occurred_at >= start,
                                                                            Entry.occurred_at < end)) or 0
    c = Closure(day=day, opening={k: str(v) for k, v in opening.items() if v},
                movements={k: str(v) for k, v in movements.items() if v},
                closing={k: str(v) for k, v in closing.items() if v}, entries_count=count,
                last_seq=last.seq if last else 0, chain_hash=last.hash if last else GENESIS,
                status="anomaly" if problems else "ok", signature="")
    c.signature = _sign(closure_payload(c))
    AccSession.add(c)
    AccSession.flush()
    if problems:
        raise_anomaly("daily_closure", f"Clôture du {day:%d/%m/%Y} : {len(problems)} incohérence(s).",
                      {"day": day.isoformat(), "problems": problems[:50]})
    return c, True


def raise_anomaly(kind, description, details=None):
    a = Anomaly(kind=kind, description=description[:255], details=details or {})
    AccSession.add(a)
    AccSession.flush()
    return a


def resolve_anomaly(anomaly_id, actor, status, resolution, correction_seq=None):
    a = AccSession.get(Anomaly, anomaly_id)
    if not a:
        raise NotFound("Anomalie introuvable.")
    if a.status != "open":
        raise DomainError("Anomalie déjà traitée.")
    if status not in ("justified", "corrected"):
        raise DomainError("Statut invalide.")
    if len((resolution or "").strip()) < 10:
        raise DomainError("Expliquez la justification ou la correction.")
    if status == "corrected":
        if not correction_seq or not AccSession.get(Entry, int(correction_seq)):
            raise DomainError("Une correction doit référencer l'écriture autorisée qui la porte.")
        resolution = f"{resolution.strip()} (écriture n°{int(correction_seq)})"
    a.status, a.resolution, a.resolved_by, a.resolved_at = status, resolution.strip(), actor, utcnow()
    return a


def integrity_check():
    problems = verify_chain()
    for c in AccSession.scalars(select(Closure)):
        if not verify_closure(c):
            problems.append({"problem": f"Signature invalide pour la clôture du {c.day:%d/%m/%Y}."})
    if problems:
        raise_anomaly("integrity", f"Contrôle d'intégrité : {len(problems)} problème(s).", {"problems": problems[:50]})
    return problems


def anomalies(status=None):
    q = select(Anomaly).order_by(Anomaly.created_at.desc()).limit(300)
    if status:
        q = q.where(Anomaly.status == status)
    return [{"id": a.id, "kind": a.kind, "description": a.description, "details": a.details, "status": a.status,
             "resolution": a.resolution, "resolved_by": a.resolved_by,
             "created_at": a.created_at.isoformat()} for a in AccSession.scalars(q)]


def closures(limit=60):
    return [{"day": c.day.isoformat(), "status": c.status, "entries": c.entries_count, "last_seq": c.last_seq,
             "valid_signature": verify_closure(c), "closing": c.closing}
            for c in AccSession.scalars(select(Closure).order_by(Closure.day.desc()).limit(limit))]


def close_pending(today=None):
    """Clôture toutes les journées passées non clôturées depuis la première écriture."""
    today = today or local_today()
    first = AccSession.scalar(select(func.min(Entry.occurred_at)))
    if first is None:
        return 0
    day = first.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz()).date()
    last_closed = AccSession.scalar(select(func.max(Closure.day)))
    if last_closed:
        day = max(day, last_closed + timedelta(days=1))
    count = 0
    while day < today:
        _, created = daily_close(day)
        count += int(created)
        day += timedelta(days=1)
    return count


def parse_day(value, default=None):
    if not value:
        return default
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise DomainError("Date invalide.")
