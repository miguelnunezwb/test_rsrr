"""Unit tests for retrieval parent-context helpers."""

from __future__ import annotations

import pytest

from rsrs.reporting.hierarchy import HierarchyCycleError
from rsrs.retrieval.parent_context import (
    ancestor_entity_ids_for_entities,
    confirmed_parent_chunk_ids,
    decode_entity_ids,
    encode_entity_ids,
    entity_ids_for_chunk,
    likely_parent_chunk_ids,
)


def _ent(eid: str, name: str, chunks: list[str]) -> dict:
    return {
        "entity_id": eid,
        "canonical_name": name,
        "source_chunk_ids": chunks,
    }


def _rel(
    rid: str,
    subj: str,
    pred: str,
    obj: str,
    chunk: str = "c1",
) -> dict:
    return {
        "relationship_id": rid,
        "subject_entity_id": subj,
        "predicate": pred,
        "object_entity_id": obj,
        "source_chunk_id": chunk,
        "document_id": "doc1",
    }


def test_encode_decode_pipe_delimited_ids() -> None:
    assert encode_entity_ids(["e2", "e1", "e1", ""]) == "e1|e2"
    assert decode_entity_ids("e1|e2") == ["e1", "e2"]
    assert decode_entity_ids("") == []
    assert decode_entity_ids(None) == []
    assert decode_entity_ids("  e1 | | e2 ") == ["e1", "e2"]
    assert encode_entity_ids([]) == ""


def test_entity_ids_from_source_chunk_ids() -> None:
    entities = [
        _ent("e1", "Direction", ["c1", "c2"]),
        _ent("e2", "Ministere", ["c2"]),
        _ent("", "skip", ["c3"]),
    ]
    assert entity_ids_for_chunk("c1", entities) == ["e1"]
    assert entity_ids_for_chunk("c2", entities) == ["e1", "e2"]
    assert entity_ids_for_chunk("missing", entities) == []


def test_ancestor_entity_ids_only_from_part_of() -> None:
    relationships = [
        _rel("r1", "dir", "part_of", "min"),
        _rel("r2", "div", "part_of", "dir"),
    ]
    assert ancestor_entity_ids_for_entities(["div"], relationships) == ["dir", "min"]
    assert ancestor_entity_ids_for_entities(["dir"], relationships) == ["min"]
    assert ancestor_entity_ids_for_entities(["min"], relationships) == []


def test_reports_to_does_not_add_an_ancestor() -> None:
    relationships = [_rel("r1", "dir", "reports_to", "min")]
    assert ancestor_entity_ids_for_entities(["dir"], relationships) == []


def test_empty_ancestor_list_when_parent_is_unknown() -> None:
    assert ancestor_entity_ids_for_entities(["dir"], []) == []
    assert ancestor_entity_ids_for_entities(["dir"], [_rel("r1", "other", "part_of", "min")]) == []


def test_cycle_still_raises() -> None:
    relationships = [
        _rel("r1", "a", "part_of", "b"),
        _rel("r2", "b", "part_of", "a"),
    ]
    with pytest.raises(HierarchyCycleError):
        ancestor_entity_ids_for_entities(["a"], relationships)


def test_confirmed_parent_fetch_returns_parent_chunks() -> None:
    entities = [
        _ent("dir", "Direction des Marches", ["c_child"]),
        _ent("min", "Ministere de l Education", ["c_parent", "c_parent_b"]),
    ]
    relationships = [_rel("r1", "dir", "part_of", "min")]
    assert confirmed_parent_chunk_ids("c_child", entities, relationships) == [
        "c_parent",
        "c_parent_b",
    ]


def test_confirmed_parent_empty_without_part_of() -> None:
    entities = [
        _ent("dir", "Direction des Marches", ["c_child"]),
        _ent("min", "Ministere de l Education", ["c_parent"]),
    ]
    relationships = [_rel("r1", "dir", "reports_to", "min")]
    assert confirmed_parent_chunk_ids("c_child", entities, relationships) == []


def test_no_part_of_returns_likely_same_doc_context_and_does_not_create_edge() -> None:
    entities = [
        _ent(
            "dir",
            "Direction des Marches du Ministere de l Education",
            ["c_child"],
        ),
        _ent("min", "Ministere de l Education", ["c_parent"]),
    ]
    relationships: list[dict] = []
    seed = {
        "chunk_id": "c_child",
        "document_id": "doc1",
        "section_heading": "2.1 Direction des Marches",
    }
    same_doc = [
        seed,
        {
            "chunk_id": "c_parent",
            "document_id": "doc1",
            "section_heading": "2 Ministere de l Education",
        },
        {
            "chunk_id": "c_other",
            "document_id": "doc1",
            "section_heading": "3 Autre",
        },
    ]
    extra = likely_parent_chunk_ids(seed, same_doc, entities)
    assert "c_parent" in extra
    assert "c_child" not in extra
    assert relationships == []
    assert confirmed_parent_chunk_ids("c_child", entities, relationships) == []


def test_likely_parent_uses_section_heading() -> None:
    entities = [_ent("dir", "Direction X", ["c_child"])]
    seed = {
        "chunk_id": "c_child",
        "document_id": "doc1",
        "section_heading": "Chapitre 2 Direction X",
    }
    same_doc = [
        seed,
        {
            "chunk_id": "c_head",
            "document_id": "doc1",
            "section_heading": "Chapitre 2",
        },
    ]
    assert likely_parent_chunk_ids(seed, same_doc, entities) == ["c_head"]
