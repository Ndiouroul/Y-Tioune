"""Contrôle d'accès basé sur les rôles (README §3)."""

from __future__ import annotations

from functools import wraps

from flask import abort, g, redirect, request, session, url_for

from ..domain.roles import ROLE_LABELS


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            return redirect(url_for("login", next=request.full_path))
        return view(*args, **kwargs)
    return wrapped


def roles_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = g.get("user")
            if user is None:
                return redirect(url_for("login", next=request.full_path))
            if user.role not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def role_label(role: str) -> str:
    return ROLE_LABELS.get(role, role or "Invité")
