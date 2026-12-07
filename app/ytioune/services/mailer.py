"""Envoi d'emails transactionnels (Cons Mail) et de SMS.

Sans configuration SMTP, les messages sont écrits dans le journal applicatif
(et dans storage/outbox_mail.log) : le développement reste possible sans compte mail.
"""
import logging
import os
import smtplib
import ssl
import threading
from email.message import EmailMessage

from flask import current_app, render_template

log = logging.getLogger("ytioune.mail")
_file_lock = threading.Lock()


def _dev_log(kind, to, subject, body):
    log.warning("[%s non envoyé – mode dev] à=%s sujet=%s", kind, to, subject)
    path = os.path.join(current_app.config["STORAGE_PATH"], "outbox_mail.log")
    with _file_lock, open(path, "a", encoding="utf-8") as fh:
        fh.write(f"--- {kind} → {to}\nSujet : {subject}\n{body}\n\n")


SUBJECTS_EN = {"activation": "Your Yessal-Gui access", "reset": "Reset your Yessal-Gui password"}


def _recipient_lang(to, lang=None):
    """Langue du destinataire (readme_cons §33) : préférence du compte, sinon français."""
    if lang:
        return lang
    try:
        from sqlalchemy import select
        from ..db import Session
        from ..models import User
        return Session.scalar(select(User.language).where(User.email == to)) or "fr"
    except Exception:
        return "fr"


def _template(template, lang):
    """Gabarit localisé emails/<nom>.<langue>.html s'il existe, sinon le gabarit français."""
    if lang and lang != "fr":
        name = f"emails/{template}.{lang}.html"
        try:
            current_app.jinja_env.get_template(name)
            return name
        except Exception:
            pass
    return f"emails/{template}.html"


def send_email(to, subject, template, lang=None, **context):
    cfg = current_app.config
    lang = _recipient_lang(to, lang)
    if lang == "en" and template in SUBJECTS_EN:
        subject = SUBJECTS_EN[template]
    html = render_template(_template(template, lang), subject=subject, lang=lang, **context)
    text = context.get("text") or subject
    if not cfg.get("MAIL_SERVER") or not cfg.get("MAIL_USERNAME") or not cfg.get("MAIL_PASSWORD") or cfg.get("TESTING"):
        _dev_log("EMAIL", to, subject, context.get("link") or text)
        return False
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg.get("MAIL_DEFAULT_SENDER") or cfg["MAIL_USERNAME"]
    msg["To"] = to
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    try:
        if cfg.get("MAIL_USE_SSL"):
            with smtplib.SMTP_SSL(cfg["MAIL_SERVER"], cfg["MAIL_PORT"], context=ssl.create_default_context(), timeout=20) as s:
                s.login(cfg["MAIL_USERNAME"], cfg["MAIL_PASSWORD"])
                s.send_message(msg)
        else:
            with smtplib.SMTP(cfg["MAIL_SERVER"], cfg["MAIL_PORT"], timeout=20) as s:
                if cfg.get("MAIL_USE_TLS"):
                    s.starttls(context=ssl.create_default_context())
                s.login(cfg["MAIL_USERNAME"], cfg["MAIL_PASSWORD"])
                s.send_message(msg)
        return True
    except Exception as exc:  # l'échec d'envoi ne doit pas casser l'opération métier
        log.error("Échec d'envoi email à %s : %s", to, exc)
        return False


def send_sms(phone, text):
    """SMS via une passerelle HTTP générique (SMS_GATEWAY_URL + SMS_GATEWAY_TOKEN).

    Sans passerelle : en développement le message est journalisé ; en production il ne l'est
    jamais en clair (un code OTP ne doit pas se retrouver dans les journaux).
    """
    if not phone:
        return False
    cfg = current_app.config
    url, token = cfg.get("SMS_GATEWAY_URL"), cfg.get("SMS_GATEWAY_TOKEN")
    if url and token and not cfg.get("TESTING"):
        try:
            import requests
            resp = requests.post(url, json={"to": phone, "text": text}, timeout=15,
                                 headers={"Authorization": f"Bearer {token}"})
            if resp.status_code < 300:
                return True
            log.error("Passerelle SMS : réponse %s", resp.status_code)
        except Exception as exc:  # l'échec d'envoi ne doit pas casser l'opération
            log.error("Passerelle SMS indisponible : %s", exc)
        return False
    if cfg.get("ENV") == "production":
        log.error("Aucune passerelle SMS configurée : SMS vers %s non envoyé.", phone[:4] + "…")
        return False
    _dev_log("SMS", phone, text[:60], text)
    return False
