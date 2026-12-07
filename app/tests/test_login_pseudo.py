"""Connexion Yessal-Gui : nom d'utilisateur et mot de passe uniquement (l'email ne permet plus de se connecter)."""
import pytest

from ytioune.services import identity
from ytioune.utils import DomainError

from .conftest import PWD


def test_login_by_username_only(app, world, client):
    assert identity.authenticate("Client", PWD).email == "client@test.local"  # insensible à la casse
    with pytest.raises(DomainError):
        identity.authenticate("client@test.local", PWD)
    page = client.get("/connexion").data.decode()
    assert "Nom d&#39;utilisateur" in page or "Nom d'utilisateur" in page
    assert 'type="email"' not in page and "Email ou pseudo" not in page and "Yessal-Gui" in page
