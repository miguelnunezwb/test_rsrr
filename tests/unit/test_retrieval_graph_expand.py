"""Unit tests for retrieval graph expansion helpers."""

from __future__ import annotations

from rsrs.retrieval.graph_expand import (
    GraphEdge,
    candidate_chunk_ids,
    graph_fact_lines,
    index_entities_by_chunk,
    walk_graph,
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
    chunk: str,
    doc: str = "doc1",
) -> dict:
    return {
        "relationship_id": rid,
        "subject_entity_id": subj,
        "predicate": pred,
        "object_entity_id": obj,
        "source_chunk_id": chunk,
        "document_id": doc,
    }


def test_index_entities_by_chunk() -> None:
    entities = [
        _ent("e1", "A", ["c1", "c2"]),
        _ent("e2", "B", ["c2"]),
        _ent("", "skip", ["c3"]),
    ]
    idx = index_entities_by_chunk(entities)
    assert idx == {"c1": {"e1"}, "c2": {"e1", "e2"}}


def test_one_hop_walk_stable_order() -> None:
    entities = [
        _ent("a", "Actor", ["seed"]),
        _ent("b", "Program", ["other"]),
        _ent("c", "Facility", ["far"]),
    ]
    relationships = [
        _rel("r2", "a", "funds", "c", "far"),
        _rel("r1", "a", "oversees", "b", "other"),
    ]
    edges = walk_graph(
        ["seed"],
        entities,
        relationships,
        max_hops=1,
        hub_degree_cap=25,
        max_edges=60,
    )
    assert [e.relationship_id for e in edges] == ["r1", "r2"]
    assert all(e.hop == 1 for e in edges)
    assert all(e.seed_chunk_id == "seed" for e in edges)


def test_two_hop_walk() -> None:
    entities = [
        _ent("a", "Actor", ["seed"]),
        _ent("b", "Mid", ["m"]),
        _ent("c", "End", ["end"]),
    ]
    relationships = [
        _rel("r_ab", "a", "oversees", "b", "m"),
        _rel("r_bc", "b", "funds", "c", "end"),
    ]
    edges = walk_graph(
        ["seed"],
        entities,
        relationships,
        max_hops=2,
        hub_degree_cap=25,
        max_edges=60,
    )
    assert [e.relationship_id for e in edges] == ["r_ab", "r_bc"]
    assert edges[0].hop == 1
    assert edges[1].hop == 2


def test_hub_keeps_direct_edges_but_blocks_walk() -> None:
    # Hub h connects to many entities. Seed a touches h. h also touches z.
    # Walk should keep a-h but not expand through h to z.
    entities = [
        _ent("a", "Actor", ["seed"]),
        _ent("h", "HubConcept", ["hub"]),
        _ent("z", "Far", ["far"]),
    ]
    relationships = [
        _rel("r_ah", "a", "related_to", "h", "hub"),
        _rel("r_hz", "h", "related_to", "z", "far"),
    ]
    # Give the hub high degree with extra edges so degree > cap.
    for i in range(5):
        eid = f"x{i}"
        entities.append(_ent(eid, f"X{i}", [f"cx{i}"]))
        relationships.append(_rel(f"r_hx{i}", "h", "related_to", eid, f"cx{i}"))

    edges = walk_graph(
        ["seed"],
        entities,
        relationships,
        max_hops=2,
        hub_degree_cap=3,
        max_edges=60,
    )
    ids = {e.relationship_id for e in edges}
    assert "r_ah" in ids
    assert "r_hz" not in ids


def test_max_edges_and_hop_limit() -> None:
    entities = [_ent("a", "Actor", ["seed"])]
    relationships = []
    for i in range(10):
        eid = f"b{i}"
        entities.append(_ent(eid, f"B{i}", [f"c{i}"]))
        relationships.append(_rel(f"r{i}", "a", "oversees", eid, f"c{i}"))

    edges = walk_graph(
        ["seed"],
        entities,
        relationships,
        max_hops=1,
        hub_degree_cap=100,
        max_edges=3,
    )
    assert len(edges) == 3

    edges_hop0 = walk_graph(
        ["seed"],
        entities,
        relationships,
        max_hops=0,
        hub_degree_cap=100,
        max_edges=60,
    )
    assert edges_hop0 == []


def test_empty_seeds_or_graph() -> None:
    entities = [_ent("a", "Actor", ["seed"])]
    relationships = [_rel("r1", "a", "oversees", "b", "other")]
    assert walk_graph([], entities, relationships) == []
    assert walk_graph(["seed"], entities, []) == []
    assert walk_graph(["no_match"], entities, relationships) == []


def test_candidate_chunk_ids_skips_present() -> None:
    edges = [
        GraphEdge("r1", "a", "b", "funds", "c_new", "d", 1, "seed"),
        GraphEdge("r2", "a", "c", "funds", "c_old", "d", 1, "seed"),
        GraphEdge("r3", "a", "d", "funds", "c_new", "d", 1, "seed"),
        GraphEdge("r4", "a", "e", "funds", "", "d", 1, "seed"),
    ]
    assert candidate_chunk_ids(edges, ["c_old", "seed"]) == ["c_new"]


def test_graph_fact_lines_names_and_fallback() -> None:
    edges = [
        GraphEdge("rel-1", "a", "b", "funds", "c1", "d1", 1, "seed"),
        GraphEdge("rel-2", "a", "missing", "oversees", "c2", "d1", 2, "seed"),
    ]
    entity_by_id = {
        "a": {"canonical_name": "Ministry"},
        "b": {"canonical_name": "Program X"},
    }
    lines = graph_fact_lines(edges, entity_by_id)
    assert lines[0] == {
        "graph_fact_id": "g_rel-1",
        "subject": "Ministry",
        "predicate": "funds",
        "object": "Program X",
        "source_chunk_id": "c1",
        "document_id": "d1",
        "hop": 1,
    }
    assert lines[1]["object"] == "missing"
    assert lines[1]["graph_fact_id"] == "g_rel-2"
