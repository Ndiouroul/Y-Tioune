"""Proxy de l'assistant IA conversationnel (readme_md.md §6).

L'application envoie les requêtes à un service d'inférence OpenAI-compatible :

* local en développement : ``MODEL_GENERATIVE_URL`` (ex. http://model_generative:5001) ;
* distant en production : URL d'une instance GPU (Vast.ai ou autre), protégée
  par ``MODEL_GENERATIVE_API_KEY``.

Si le service n'est pas joignable, un assistant local à base de règles répond
depuis le catalogue : l'interface reste utilisable hors ligne.
"""

from __future__ import annotations

import logging
import os
from typing import List, Optional

import requests

logger = logging.getLogger("y-tioune.assistant")

SYSTEM_PROMPT = (
    "Tu es l'assistant de la plateforme Maison d'incubation / Y-Tioune, une "
    "plateforme d'approvisionnement en denrées alimentaires. Tu aides les "
    "clients à comparer les produits, connaître les prix, composer un panier "
    "et comprendre les paliers de prêt. Réponds en français, de façon concise, "
    "et ne promets jamais un prix ou un stock absent du catalogue fourni."
)


def _endpoint() -> str:
    base = os.getenv("MODEL_GENERATIVE_URL", "").strip().rstrip("/")
    if not base:
        return ""
    if base.endswith("/v1"):
        return base + "/chat/completions"
    return base + "/v1/chat/completions"


def service_disponible() -> bool:
    return bool(_endpoint())


def _appel_modele(messages: List[dict]) -> Optional[str]:
    url = _endpoint()
    if not url:
        return None
    headers = {"Content-Type": "application/json"}
    token = os.getenv("MODEL_GENERATIVE_API_KEY", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    payload = {
        "model": os.getenv("MODEL_GENERATIVE_MODEL", "local-model"),
        "messages": messages,
        "temperature": float(os.getenv("MODEL_TEMPERATURE", "0.3")),
        "max_tokens": int(os.getenv("MODEL_MAX_TOKENS", "512")),
    }
    try:
        response = requests.post(
            url, json=payload, headers=headers,
            timeout=float(os.getenv("MODEL_TIMEOUT_SECONDS", "20")))
        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"]["content"].strip()
    except Exception:  # pragma: no cover - dépend du service distant
        logger.warning("Assistant IA indisponible (%s)", url, exc_info=True)
        return None


def _reponse_locale(question: str, contexte: str) -> str:
    question_basse = (question or "").lower()
    if any(mot in question_basse for mot in ("palier", "prêt", "pret", "crédit",
                                             "credit", "emprunt")):
        return (
            "Les paliers de prêt vont de 15 000 F (palier 0) à 150 000 F "
            "(palier 5). Un client monte d'un palier après trois prêts soldés "
            "dans les 15 jours ; tout retard remet le compteur à zéro. Un "
            "client ne peut avoir qu'un seul prêt en cours, et le total des "
            "prêts ne peut dépasser un cinquième de l'actif global."
        )
    if any(mot in question_basse for mot in ("livraison", "commande", "retrait",
                                             "panier", "acheter")):
        return (
            "Pour commander : choisissez un point de vente, ajoutez les produits "
            "au panier puis validez. Le responsable de commune accepte la "
            "commande, le stock est acheminé au point, et vous confirmez le "
            "retrait. Vous pouvez suivre le statut dans « Mes commandes »."
        )
    if any(mot in question_basse for mot in ("prix", "produit", "catalogue",
                                             "stock", "denrée", "denree")):
        return "Voici le catalogue disponible :\n" + contexte
    return (
        "Je peux vous renseigner sur le catalogue, les prix, les stocks, la "
        "livraison et les paliers de prêt. Posez-moi une question sur un "
        "produit ou sur votre commande.\n\nCatalogue :\n" + contexte
    )


def repondre(question: str, contexte: str,
             historique: Optional[List[dict]] = None) -> dict:
    """Retourne ``{"reponse", "source"}``.

    ``source`` vaut ``"modele"`` si l'inférence distante/local a répondu, sinon
    ``"local"``.
    """
    messages = [{"role": "system", "content": SYSTEM_PROMPT},
                {"role": "system", "content": "Catalogue actuel :\n" + contexte}]
    for tour in (historique or [])[-6:]:
        role = tour.get("role")
        contenu = tour.get("content")
        if role in ("user", "assistant") and contenu:
            messages.append({"role": role, "content": contenu})
    messages.append({"role": "user", "content": question})

    reponse = _appel_modele(messages)
    if reponse:
        return {"reponse": reponse, "source": "modele"}
    return {"reponse": _reponse_locale(question, contexte), "source": "local"}
