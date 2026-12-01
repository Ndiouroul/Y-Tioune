"""Schéma de bootstrap propre à y-tioune (reconstruction).

⚠️  Hypothèse : noms de collections, arêtes et topics déduits du domaine.
À confirmer avec les sources réelles.
"""
from __future__ import annotations

from .schema import ArangoSchema, EdgeDefinition, GraphDefinition

# Laisser None tant qu'un alembic.ini réel n'est pas présent.
ALEMBIC_INI: str | None = None

ARANGO_SCHEMA = ArangoSchema(
    collections=('contrats', 'parties', 'clauses',),
    edge_collections=('signe', 'couvre', 'reference',),
    graphs=(
        GraphDefinition(
            name='contrats',
            edges=(
                EdgeDefinition('signe', ('parties',), ('contrats',)),
                EdgeDefinition('couvre', ('contrats',), ('clauses',)),
                EdgeDefinition('reference', ('contrats',), ('contrats',))
            ),
        ),
    ),
)

BUCKETS = ('y-tioune-contracts', 'y-tioune-documents',)
TOPICS = ('contract.created', 'contract.signed',)
