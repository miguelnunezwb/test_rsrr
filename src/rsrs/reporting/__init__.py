"""Helpers that turn graph entities into report actors.

Notebook 09 matches fact names to gold_kg_entities and rolls children
up with part_of edges. Tests run locally with no Spark.
"""

from rsrs.reporting.entities import (
    ActorMatch,
    attach_matches,
    match_name,
    normalize_name,
    unmatched_actors,
)
from rsrs.reporting.hierarchy import (
    HierarchyCycleError,
    ResolvedEntity,
    build_actor_records,
    build_table_actors,
    identity_gaps,
    resolve_hierarchy,
    walk_to_root,
)

__all__ = [
    "ActorMatch",
    "HierarchyCycleError",
    "ResolvedEntity",
    "attach_matches",
    "build_actor_records",
    "build_table_actors",
    "identity_gaps",
    "match_name",
    "normalize_name",
    "resolve_hierarchy",
    "unmatched_actors",
    "walk_to_root",
]
