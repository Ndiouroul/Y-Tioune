"""Relations dans ArangoDB (socle.graph) : modèle sans donnée personnelle, projection réelle si ArangoDB de test.

Généré depuis socle/tests/project_graph_template.py. Projection réelle : ARANGO_TEST_URL (et ARANGO_TEST_PASSWORD).
"""
import os
import tempfile

import pytest

URL = os.getenv("ARANGO_TEST_URL")
SENSITIVE = {"email", "phone", "first_name", "last_name", "password_hash", "secret_hash", "customer_name",
             "customer_phone", "customer_email", "address", "lat", "lng", "birth_year", "whatsapp", "token_hash"}


def test_graph_model_excludes_personal_data():
    from ytioune.services import graph
    names = {v.name for v in graph.VERTICES}
    for v in graph.VERTICES:
        assert not SENSITIVE & set(v.fields), v.name
    for e in graph.EDGES:
        assert e.frm in names and e.to in names, e.name
        assert not SENSITIVE & set(e.fields), e.name


def test_graph_disabled_without_arango(app):
    from ytioune.services import graph
    app.config["ARANGO_URL"] = ""
    assert graph.sync() == "disabled" and graph.stats() == {}


@pytest.mark.skipif(not URL, reason="ArangoDB de test non fourni (ARANGO_TEST_URL)")
def test_graph_projection(app):
    from ytioune.db import Session
    from ytioune.seed import seed_demo
    from ytioune.services import graph
    seed_demo()
    Session.commit()
    app.config.update(ARANGO_URL=URL, ARANGO_DB="test_ytioune", ARANGO_USER="root",
                      ARANGO_PASSWORD=os.getenv("ARANGO_TEST_PASSWORD", ""))
    graph.g._state.update(db=None, last=0.0)
    report = graph.rebuild()
    assert sum(report.values()) > 0
    again = graph.g.sync(Session, graph.GRAPH, graph.VERTICES, graph.EDGES)
    assert again == report  # réconciliation idempotente
    stats = graph.stats()
    assert all(stats[c] <= report[c] for c in report)
    db = graph.g.connect()
    edge = next((e for e in graph.EDGES if stats.get(e.name)), None)
    if edge is not None:
        doc = next(iter(db.collection(edge.name).all(limit=1)))
        coll, key = doc["_from"].split("/", 1)
        assert any(n["relation"] == edge.name for n in graph.neighbors(coll, key))
    for v in graph.VERTICES:
        for doc in db.collection(v.name).all(limit=5):
            assert not SENSITIVE & set(doc), v.name
    with tempfile.TemporaryDirectory() as d:
        assert graph.export(d) == sum(stats.values())
