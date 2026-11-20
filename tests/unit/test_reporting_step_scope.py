"""Unit tests for trimming the actor registry to one writing step."""

from __future__ import annotations

from rsrs.reporting.entities import attach_matches
from rsrs.reporting.hierarchy import build_actor_records
from rsrs.reporting.step_scope import (
    actor_source_chunk_ids,
    entity_chunk_ids,
    fact_names_by_entity,
    normalize_evidence_text,
    scope_actors_to_step,
)


def _ent(eid, name, aliases=None, chunks=None, country="GN"):
    return {
        "entity_id": eid,
        "canonical_name": name,
        "aliases": aliases or [],
        "country": country,
        "entity_type": "institution",
        "source_chunk_ids": chunks or [],
    }


def _part_of(rid, child, parent):
    return {
        "relationship_id": rid,
        "subject_entity_id": child,
        "predicate": "part_of",
        "object_entity_id": parent,
        "source_chunk_id": "c9",
        "document_id": "d1",
    }


def _scope(entities, rels, facts, text, step_ids):
    attach_matches(facts, entities, "GN")
    ids = [
        a["entity_id"]
        for f in facts
        for a in f.get("actors") or []
        if a.get("entity_id")
    ]
    actors = build_actor_records(ids, entities, rels)
    return scope_actors_to_step(
        actors,
        entities,
        fact_names=fact_names_by_entity(facts),
        evidence_text=normalize_evidence_text([text]),
        step_chunk_ids=step_ids,
    )


def test_entity_chunk_ids_reads_list_and_text() -> None:
    assert entity_chunk_ids({"source_chunk_ids": ["a", " b "]}) == ["a", "b"]
    assert entity_chunk_ids({"source_chunk_ids": "['a', 'b']"}) == ["a", "b"]
    assert entity_chunk_ids({"source_chunk_ids": "[a, b]"}) == ["a", "b"]
    assert entity_chunk_ids({}) == []


def test_aliases_trimmed_to_step_support() -> None:
    entities = [
        _ent(
            "men",
            "Ministère de l'Éducation nationale",
            aliases=["MEN", "Ministère de l'Éducation", "Old Name 1990"],
            chunks=["s2c1", "s4c1"],
        )
    ]
    facts = [{"actors": [{"name": "MEN"}]}]
    kept, stats = _scope(
        entities, [], facts, "Le MEN publie un plan en 2020.", {"s2c1"}
    )
    assert len(kept) == 1
    assert kept[0]["aliases"] == ["MEN"]
    assert kept[0]["surface_forms"] == ["Ministère de l'Éducation nationale", "MEN"]
    assert kept[0]["step_evidence"] == "graph"
    assert stats["aliases_dropped"] == 2


def test_alias_must_match_whole_words() -> None:
    entities = [_ent("men", "Ministère", aliases=["MEN"], chunks=["s2c1"])]
    facts = [{"actors": [{"name": "Ministère"}]}]
    kept, _ = _scope(entities, [], facts, "mention of the ministère", {"s2c1"})
    assert kept[0]["aliases"] == []


def test_parent_fields_stay_when_step_never_names_parent() -> None:
    entities = [
        _ent("dir", "Direction nationale", chunks=["s2c1"]),
        _ent("min", "Ministère", chunks=["s4c1"]),
    ]
    rels = [_part_of("r1", "dir", "min")]
    facts = [{"actors": [{"name": "Direction nationale"}]}]
    kept, _ = _scope(entities, rels, facts, "Direction nationale", {"s2c1"})
    assert kept[0]["parent_body"] == "Ministère"
    assert kept[0]["parent_actor_id"] == "min"
    assert kept[0]["root_entity_id"] == "min"


def test_fact_matched_actor_without_graph_proof_is_kept() -> None:
    entities = [_ent("a", "Agence", chunks=["s4c1"])]
    facts = [{"actors": [{"name": "Agence"}]}]
    kept, stats = _scope(entities, [], facts, "", {"s2c1"})
    assert kept[0]["step_evidence"] == "facts_only"
    assert stats["actors_dropped"] == 0


def test_actor_with_no_support_is_dropped() -> None:
    entities = [_ent("a", "Agence", chunks=["s4c1"])]
    actors = build_actor_records(["a"], entities, [])
    kept, stats = scope_actors_to_step(
        actors,
        entities,
        fact_names={},
        evidence_text=normalize_evidence_text(["autre texte"]),
        step_chunk_ids={"s2c1"},
    )
    assert kept == []
    assert stats["dropped_actor_ids"] == ["a"]


def test_official_name_in_step_text_keeps_actor() -> None:
    entities = [_ent("a", "Agence", chunks=["s4c1"])]
    actors = build_actor_records(["a"], entities, [])
    kept, _ = scope_actors_to_step(
        actors,
        entities,
        fact_names={},
        evidence_text=normalize_evidence_text(["L'Agence agit."]),
        step_chunk_ids={"s2c1"},
    )
    assert kept[0]["step_evidence"] == "text_only"


def test_unchecked_when_lookup_missing() -> None:
    entities = [_ent("a", "Agence", chunks=["s4c1"])]
    actors = build_actor_records(["a"], entities, [])
    kept, stats = scope_actors_to_step(
        actors,
        entities,
        fact_names={},
        evidence_text="",
        step_chunk_ids=None,
    )
    assert kept[0]["step_evidence"] == "unchecked"
    assert stats["graph_checked"] is False


def test_actor_source_chunk_ids_sorted_unique() -> None:
    entities = [
        _ent("a", "A", chunks=["c2", "c1"]),
        _ent("b", "B", chunks=["c2", "c3"]),
    ]
    actors = build_actor_records(["a", "b"], entities, [])
    assert actor_source_chunk_ids(actors, entities) == ["c1", "c2", "c3"]
