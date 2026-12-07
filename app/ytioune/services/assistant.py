"""Assistant conversationnel Yessal-Gui (readme_cons §11) : modèle de conversation **propre à Yessal-Gui**
(Qwen3.5-0.8B servi par Y-GPU, spécialisable par entraînement complet sur le domaine du projet).

Le backend envoie au modèle la question, un court historique et des faits publics (catalogue disponible au tarif
du client) ; jamais de données d'un autre client ni de secret. Le modèle conseille et oriente ; il ne passe ni ne
modifie aucune commande. Sans Y-GPU (non configuré, injoignable, refusé), un moteur local répond à partir du
catalogue et oriente vers les bonnes pages.
"""
import logging
import re
from datetime import timedelta

from sqlalchemy import func, select

from ..db import Session
from ..models import AssistantMessage
from ..socle import ygpu_client
from ..utils import DomainError, new_id, utcnow
from . import catalog

log = logging.getLogger("ytioune.assistant")
MAX_LEN = 1000
PER_HOUR = 30
HISTORY = 10
SYSTEM = ("Tu es l'assistant de Yessal-Gui, distributeur de produits alimentaires. Réponds en français, brièvement et "
          "poliment. Appuie-toi uniquement sur le catalogue fourni (noms, prix en FCFA, disponibilité). N'invente "
          "ni prix, ni stock, ni promotion, ni délai. Tu ne peux pas passer ni modifier de commande : oriente vers "
          "les pages Produits, Panier, Mes commandes ou Mon crédit.")


def history(user, limit=30):
    rows = Session.scalars(select(AssistantMessage).where(AssistantMessage.user_id == user.id)
                           .order_by(AssistantMessage.created_at.desc(), AssistantMessage.id.desc()).limit(limit)).all()
    return list(reversed(rows))


def _facts(user):
    return [{"produit": p.name, "famille": p.family.name if p.family else "",
             "prix_fcfa": str(catalog.price_for_user(p, user))} for p in catalog.search(only_available=True, limit=60)]


def _local(user, text):
    hits = []
    for w in re.findall(r"\w{3,}", text.lower())[:6]:
        for p in catalog.search(q=w, only_available=True, limit=5):
            if p not in hits:
                hits.append(p)
    if hits:
        lines = [f"- {p.name} : {catalog.price_for_user(p, user)} FCFA" for p in hits[:8]]
        return ("Voici les produits disponibles qui correspondent :\n" + "\n".join(lines) +
                "\nAjoutez-les depuis la page Produits, puis validez votre panier.")
    low = text.lower()
    if any(k in low for k in ("commande", "livraison", "statut")):
        return "Le suivi de vos commandes se trouve dans « Mes commandes » : chaque étape y est indiquée."
    if any(k in low for k in ("crédit", "credit", "rembours", "échéance")):
        return "Votre plafond, vos prêts et leurs échéances sont détaillés dans « Mon crédit »."
    return ("Je peux vous aider à trouver un produit et son prix, ou vous orienter vers vos commandes et votre "
            "crédit. Précisez le produit recherché (par exemple : riz, huile, sucre).")


def ask(user, text):
    text = (text or "").strip()
    if not text:
        raise DomainError("Écrivez votre question.")
    if len(text) > MAX_LEN:
        raise DomainError(f"Question trop longue ({MAX_LEN} caractères maximum).")
    recent = Session.scalar(select(func.count()).select_from(AssistantMessage).where(
        AssistantMessage.user_id == user.id, AssistantMessage.role == "user",
        AssistantMessage.created_at > utcnow() - timedelta(hours=1))) or 0
    if recent >= PER_HOUR:
        raise DomainError("Trop de questions en une heure : réessayez un peu plus tard.")
    past = [{"role": m.role, "content": m.content} for m in history(user, HISTORY)]
    Session.add(AssistantMessage(user_id=user.id, role="user", content=text))
    Session.flush()
    reply, engine = "", "local"
    if ygpu_client.enabled():
        try:
            data = ygpu_client.converse(f"etune-{user.id}", text, history=past,
                                        context={"task": "assistant_client", "instructions": SYSTEM,
                                                 "catalogue": _facts(user)},
                                        user=user.id, idempotency=new_id("asq_"))
            reply, engine = str(data.get("reply") or "").strip()[:4000], "ygpu"
        except (ygpu_client.YGPUUnavailable, ygpu_client.YGPURefused) as exc:
            log.info("Assistant Y-GPU indisponible (%s) : moteur local", exc)
    if not reply:
        reply, engine = _local(user, text), "local"
    msg = AssistantMessage(user_id=user.id, role="assistant", content=reply, engine=engine)
    Session.add(msg)
    return msg
