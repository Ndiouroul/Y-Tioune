"""Envoi d'e-mails transactionnels (activation de compte).

Utilise SMTP si ``MAIL_SERVER`` est configuré, sinon retourne ``False`` pour
que l'interface affiche le lien d'activation à la place. Aucun échec SMTP ne
doit bloquer la création d'un compte.
"""

from __future__ import annotations

import logging
import os
import smtplib
from email.message import EmailMessage

logger = logging.getLogger("y-tioune.mail")


def _config() -> dict:
    return {
        "server": os.getenv("MAIL_SERVER", "").strip(),
        "port": int(os.getenv("MAIL_PORT", "587") or 587),
        "tls": os.getenv("MAIL_USE_TLS", "true").lower() == "true",
        "ssl": os.getenv("MAIL_USE_SSL", "false").lower() == "true",
        "username": os.getenv("MAIL_USERNAME", "").strip(),
        "password": os.getenv("MAIL_PASSWORD", "").strip(),
        "sender": os.getenv("MAIL_DEFAULT_SENDER", "").strip(),
    }


def configurer() -> bool:
    return bool(_config()["server"])


def envoyer_email(destinataire: str, sujet: str, corps: str,
                  html: str = "") -> bool:
    """Envoie un e-mail. Retourne ``True`` si le serveur l'a accepté."""
    cfg = _config()
    if not cfg["server"] or not destinataire:
        logger.info("SMTP non configuré — e-mail non envoyé à %s", destinataire)
        return False

    message = EmailMessage()
    message["Subject"] = sujet
    message["From"] = cfg["sender"] or cfg["username"] or "no-reply@y-tioune.local"
    message["To"] = destinataire
    message.set_content(corps)
    if html:
        message.add_alternative(html, subtype="html")

    try:
        if cfg["ssl"]:
            serveur = smtplib.SMTP_SSL(cfg["server"], cfg["port"], timeout=10)
        else:
            serveur = smtplib.SMTP(cfg["server"], cfg["port"], timeout=10)
            if cfg["tls"]:
                serveur.starttls()
        if cfg["username"]:
            serveur.login(cfg["username"], cfg["password"])
        serveur.send_message(message)
        serveur.quit()
        return True
    except Exception:  # pragma: no cover - dépend du réseau/SMTP
        logger.exception("Échec de l'envoi de l'e-mail à %s", destinataire)
        return False


def envoyer_lien_activation(user, lien_relatif: str) -> bool:
    base = os.getenv("PUBLIC_BASE_URL", "http://localhost:5000").rstrip("/")
    lien = f"{base}{lien_relatif}"
    corps = (
        f"Bonjour {user.prenom or user.username},\n\n"
        f"Un compte {user.role} a été créé pour vous sur la plateforme "
        f"Maison d'incubation / Y-Tioune.\n\n"
        f"Finalisez votre compte et définissez votre mot de passe :\n{lien}\n\n"
        f"Ce lien expire dans 7 jours.\n"
    )
    html = (
        f"<p>Bonjour {user.prenom or user.username},</p>"
        f"<p>Un compte <strong>{user.role}</strong> a été créé pour vous.</p>"
        f"<p><a href=\"{lien}\">Finaliser mon compte</a></p>"
        f"<p>Ce lien expire dans 7 jours.</p>"
    )
    return envoyer_email(user.email, "Activation de votre compte Y-Tioune",
                         corps, html)
