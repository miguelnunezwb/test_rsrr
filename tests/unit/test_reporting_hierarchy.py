"""Unit tests for part_of roll-up and table_actors allowlists."""

from __future__ import annotations

import pytest

from rsrs.reporting.entities import attach_matches, unmatched_actors
from rsrs.reporting.hierarchy import (
    HierarchyCycleError,
    build_table_actors,
    identity_gaps,
    resolve_hierarchy,
    walk_to_root,
)


def _ent(
    eid: str,
    name: str,
    country: str = "ML",
    aliases: list[str] | None = None,
) -> dict:
    return {
        "entity_id": eid,
        "canonical_name": name,
        "aliases": aliases or [],
        "country": country,
        "entity_type": "institution",
    }


def _rel(
    rid: str,
    subj: str,
    pred: str,
    obj: str,
) -> dict:
    return {
        "relationship_id": rid,
        "subject_entity_id": subj,
        "predicate": pred,
        "object_entity_id": obj,
        "source_chunk_id": "c1",
        "document_id": "doc1",
    }


def test_child_rolls_into_parent_row() -> None:
    entities = [
        _ent("min", "Ministère de l'Éducation"),
        _ent("dmp", "Direction des Marchés publics"),
    ]
    relationships = [_rel("r1", "dmp", "part_of", "min")]
    facts = [
        {
            "actors": [
                {"name": "Direction des Marchés publics", "entity_id": "dmp"},
                {"name": "Ministère de l'Éducation", "entity_id": "min"},
            ]
        }
    ]
    rows = build_table_actors(facts, entities, relationships)
    assert [row["actor_id"] for row in rows] == ["min"]
    assert rows[0]["official_name"] == "Ministère de l'Éducation"
    assert rows[0]["rolled_up_from"] == [
        {
            "actor_id": "dmp",
            "official_name": "Direction des Marchés publics",
            "acronym": None,
        }
    ]
    assert rows[0]["parent_unknown"] is True


def test_chain_yields_depths_0_1_2() -> None:
    entities = [
        _ent("min", "Ministère"),
        _ent("dir", "Direction"),
        _ent("div", "Division"),
    ]
    relationships = [
        _rel("r1", "dir", "part_of", "min"),
        _rel("r2", "div", "part_of", "dir"),
    ]
    resolved = resolve_hierarchy(
        ["min", "dir", "div"],
        entities,
        relationships,
    )
    assert resolved["min"].depth == 0
    assert resolved["min"].root_entity_id == "min"
    assert resolved["dir"].depth == 1
    assert resolved["dir"].root_entity_id == "min"
    assert resolved["div"].depth == 2
    assert resolved["div"].root_entity_id == "min"


def test_cycle_is_rejected() -> None:
    parents = {"a": "b", "b": "a"}
    with pytest.raises(HierarchyCycleError):
        walk_to_root("a", parents)

    entities = [_ent("a", "A"), _ent("b", "B")]
    relationships = [
        _rel("r1", "a", "part_of", "b"),
        _rel("r2", "b", "part_of", "a"),
    ]
    with pytest.raises(HierarchyCycleError):
        resolve_hierarchy(["a", "b"], entities, relationships)


def test_reports_to_does_not_change_root() -> None:
    entities = [
        _ent("unit", "Direction régionale"),
        _ent("boss", "Ministère"),
    ]
    relationships = [_rel("r1", "unit", "reports_to", "boss")]
    resolved = resolve_hierarchy(["unit"], entities, relationships)
    assert resolved["unit"].root_entity_id == "unit"
    assert resolved["unit"].parent_entity_id is None
    assert resolved["unit"].parent_unknown is True
    assert resolved["unit"].depth == 0


def test_unmatched_fact_actor_flagged_and_no_row() -> None:
    entities = [_ent("min", "Ministère de l'Éducation")]
    facts = [{"actors": [{"name": "Bureau inconnu", "level": "National"}]}]
    attach_matches(facts, entities, "ML")
    rows = build_table_actors(facts, entities, [])
    gaps = unmatched_actors(facts)
    assert rows == []
    assert len(gaps) == 1
    assert gaps[0].surface_name == "Bureau inconnu"
    assert gaps[0].reason == "unmatched"
    assert identity_gaps(gaps)[0]["actor_id"] == ""


def test_entity_without_parent_stays_own_row() -> None:
    entities = [_ent("dir", "Direction des Études")]
    facts = [{"actors": [{"name": "Direction des Études", "entity_id": "dir"}]}]
    rows = build_table_actors(facts, entities, [])
    assert len(rows) == 1
    assert rows[0]["actor_id"] == "dir"
    assert rows[0]["parent_unknown"] is True
    assert rows[0]["rolled_up_from"] == []
