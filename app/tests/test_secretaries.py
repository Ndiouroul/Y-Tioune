"""Comptes secrétaires : délégation des droits du responsable, avis au propriétaire."""
import pytest
from sqlalchemy import select

from ytioune.db import Session
from ytioune.models import ActivationToken, Notification, Product
from ytioune.services import access, catalog, identity, secretaries
from ytioune.utils import Forbidden, utcnow



def _owner_watch(owner):
    return Session.scalars(select(Notification.title).where(Notification.user_id == owner.id,
                                                            Notification.category == "owner_watch")).all()


def test_secretary_inherits_boss_rights_and_owner_is_told(app, world, monkeypatch):
    sent = []
    monkeypatch.setattr("ytioune.services.identity.mailer.send_email", lambda *a, **k: sent.append(a))
    monkeypatch.setattr("ytioune.services.mailer.send_email", lambda *a, **k: sent.append(a))
    owner, gerant = world["owner"], world["gerant"]
    owner.is_owner = True
    product = Session.scalars(select(Product)).first()

    # Les responsables de terrain sans facturation n'ont pas de secrétaire ; dashwood non plus.
    assert not secretaries.can_delegate(world["pm"]) and not secretaries.can_delegate(world["agent"])
    src = secretaries.sources(gerant)
    assert len(src) == 1

    user, ra = secretaries.create(gerant, "secretaire@test.local", src[0][0], "http://x")
    assert user.state == "pending_activation" and ra.delegate_of_id == gerant.id
    assert Session.scalar(select(ActivationToken).where(ActivationToken.user_id == user.id))
    assert "Compte secrétaire créé" in _owner_watch(owner)

    # Inscription complétée : mêmes droits que le gérant (modification des produits).
    user.state = "active"
    Session.flush()
    assert access.has_role(user, "department_manager") and catalog.can_modify(user)
    catalog.set_prices(user, product, {"direct": str(product.direct_price + 100)}, "test")
    assert any(t.startswith("Prix modifiés") for t in _owner_watch(owner))

    # Pas de délégation en cascade, pas de compte propriétaire.
    assert not secretaries.can_delegate(user)
    with pytest.raises(Forbidden):
        secretaries.create(user, "s2@test.local", ra.id, "http://x")
    with pytest.raises(Forbidden):
        identity.create_staff(user, "o2@test.local", "owner", None, "http://x")

    # Le gérant perd son rôle : la secrétaire perd ses droits.
    boss_ra = Session.get(type(ra), src[0][0])
    boss_ra.status, boss_ra.ended_at = "revoked", utcnow()
    Session.flush()
    assert not access.has_role(user, "department_manager") and not catalog.can_modify(user)


def test_product_edit_limited_to_billing_managers(app, world):
    product = Session.scalars(select(Product)).first()
    assert catalog.can_modify(world["gerant"])
    assert catalog.can_modify(world["owner"])
    for who in ("commune", "quartier", "pm", "accountant"):
        assert not catalog.can_modify(world[who])
    with pytest.raises(Forbidden):
        catalog.set_prices(world["quartier"], product, {"direct": "1"})


def test_owner_secretary_and_revocation(app, world, monkeypatch):
    monkeypatch.setattr("ytioune.services.identity.mailer.send_email", lambda *a, **k: None)
    owner = world["owner"]
    sec, ra = secretaries.create(owner, "assistante@test.local", secretaries.sources(owner)[0][0], "http://x")
    sec.state = "active"
    Session.flush()
    assert access.is_global(sec) and access.is_secretary(sec)
    secretaries.revoke(owner, ra.id, "fin de mission")
    Session.flush()
    assert not access.has_role(sec, "owner")
