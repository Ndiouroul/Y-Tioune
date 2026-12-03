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
    sender = os.getenv("MAIL_DEFAULT_SENDER", "").strip()
    username = os.getenv("MAIL_USERNAME", "").strip() or sender
    return {
        "server": os.getenv("MAIL_SERVER", "").strip(),
        "port": int(os.getenv("MAIL_PORT", "587") or 587),
        "tls": os.getenv("MAIL_USE_TLS", "true").lower() == "true",
        "ssl": os.getenv("MAIL_USE_SSL", "false").lower() == "true",
        "username": username,
        "password": os.getenv("MAIL_PASSWORD", "").strip(),
        "sender": sender or username,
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
    logo = f"{base}/static/files/favicon.svg"
    role = getattr(user, "role", "utilisateur")
    prenom = (getattr(user, "prenom", "") or "").strip()
    nom_affiche = prenom or getattr(user, "username", "utilisateur")
    corps = (
        f"Bonjour {nom_affiche},\n\n"
        f"Un compte ({role}) a été créé pour vous sur la plateforme Yessal-Gui.\n\n"
        f"Finalisez votre inscription (pseudonyme, mot de passe, nom, téléphone, etc.) :\n{lien}\n\n"
        f"Ce lien expire dans 7 jours.\n"
    )
    html = f"""
<div style="margin:0;padding:24px;background:#f4f8fb;font-family:Arial,Helvetica,sans-serif;color:#182230;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:640px;margin:0 auto;background:#ffffff;border-radius:20px;overflow:hidden;border:1px solid #e3edf4;">
    <tr>
      <td style="background:linear-gradient(135deg,#0a6fb1,#02a2f8);padding:28px 32px;color:#fff;">
        <div style="display:flex;align-items:center;gap:12px;">
          <img src="{logo}" alt="Yessal-Gui" width="44" height="44" style="border-radius:12px;background:#fff;display:block;">
          <div>
            <div style="font-size:24px;font-weight:700;line-height:1.2;">Yessal-Gui</div>
            <div style="font-size:13px;opacity:.92;">Plateforme de distribution et de pilotage</div>
          </div>
        </div>
      </td>
    </tr>
    <tr>
      <td style="padding:32px;">
        <p style="margin:0 0 14px;font-size:16px;">Bonjour {nom_affiche},</p>
        <p style="margin:0 0 18px;font-size:15px;line-height:1.6;color:#4b5d70;">
          Un compte <strong style="color:#0186cc;">{role}</strong> a été créé pour vous sur <strong>Yessal-Gui</strong>.
          Cliquez sur le bouton ci-dessous pour valider votre adresse e-mail et finaliser votre inscription.
        </p>
        <p style="margin:24px 0;">
          <a href="{lien}" style="display:inline-block;padding:14px 22px;background:#02a2f8;color:#ffffff;text-decoration:none;border-radius:12px;font-weight:700;font-size:15px;">Finaliser mon inscription</a>
        </p>
        <p style="margin:0 0 10px;font-size:13px;color:#607386;">Si le bouton ne fonctionne pas, copiez ce lien :</p>
        <p style="margin:0 0 22px;font-size:13px;word-break:break-all;"><a href="{lien}" style="color:#0186cc;">{lien}</a></p>
        <div style="padding:14px 16px;background:#f4faff;border:1px solid #dceef8;border-radius:12px;font-size:13px;color:#4b5d70;">
          Ce lien expire dans <strong>7 jours</strong>. Si vous n'êtes pas à l'origine de cette demande, vous pouvez ignorer cet e-mail.
        </div>
      </td>
    </tr>
    <tr>
      <td style="padding:20px 32px;background:#f8fbfd;border-top:1px solid #e8eff5;font-size:12px;color:#6b7d8d;">
        © Yessal-Gui — Distribution responsable, données traçables, impact local.
      </td>
    </tr>
  </table>
</div>
"""
    return envoyer_email(user.email, "Activez votre compte Yessal-Gui", corps, html)
