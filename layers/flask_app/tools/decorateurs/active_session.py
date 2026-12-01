from functools import wraps
from flask import session, redirect, url_for, flash, request


def login_required(f):
    @wraps(f)  # 👈 Crucial pour que Flask conserve le nom original de tes fonctions de routes
    def decorated_function(*args, **kwargs):
        if "user_matricule" not in session:
            flash("Vous devez être connecté pour accéder à cette page.", "warning")

            return redirect(url_for('main.login', next=request.url))

        return f(*args, **kwargs)

    return decorated_function
