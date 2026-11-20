"""Unit tests for graph expansion policy, budget, scope, dedupe, and batch lookups."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from rsrs.reporting.hierarchy import HierarchyCycleError
from rsrs.retrieval.graph_expand import (
    GraphEdge,
    build_graph_index,
    walk_graph,
    walk_graph_indexed,
)
from rsrs.retrieval.graph_policy import (
    GRAPH_OFF,
    eligibility_for_sub_section,
    eligibility_where,
    graph_budget,
    graph_policy_errors,
    is_eligible_row,
    order_candidates,
    parse_graph_expansion,
    plan_graph_additions,
    resolve_graph_policy,
    seed_refs_for_chunks,
    unique_seed_chunks,
)
from rsrs.retrieval.parent_context import (
    ancestor_entity_ids_for_entities,
    build_parent_index,
    confirmed_parent_chunk_ids,
    confirmed_parent_chunk_ids_batch,
    entity_ids_for_chunk,
    hierarchy_ids_for_chunks,
)

ROOT = Path(__file__).resolve().parents[2]


# -- Policy parsing ------------------------------------------------------------


def test_missing_field_means_off() -> None:
    assert parse_graph_expansion(None, where="x") is None
    assert resolve_graph_policy({"id": "s"}) == GRAPH_OFF
    assert resolve_graph_policy({"id": "s", "retrieval": {}}) == GRAPH_OFF


def test_default_hops_is_one() -> None:
    policy = parse_graph_expansion({"enabled": True}, where="x")
    assert policy is not None and policy.enabled and policy.max_hops == 1


@pytest.mark.parametrize(
    "raw",
    [
        {"enabled": "yes"},
        {"max_hops": 2},
        {"enabled": True, "max_hops": 0},
        {"enabled": True, "max_hops": 4},
        {"enabled": True, "max_hops": True},
        {"enabled": True, "max_hops": 1.5},
        {"enabled": True, "extra": 1},
        "on",
    ],
)
def test_bad_policy_is_an_error(raw) -> None:
    sub = {"id": "s", "retrieval": {"graph_expansion": raw}}
    assert graph_policy_errors(sub)


def test_policy_errors_cover_paragraphs_and_tables() -> None:
    sub = {
        "id": "s",
        "paragraphs": [{"id": "p", "retrieval": {"graph_expansion": {"enabled": 1}}}],
        "tables": [{"id": "t", "retrieval": {"graph_expansion": {"enabled": True, "max_hops": 9}}}],
    }
    errors = graph_policy_errors(sub)
    assert len(errors) == 2
    assert any("paragraph 'p'" in e for e in errors)
    assert any("table 't'" in e for e in errors)


def test_paragraph_and_table_override_the_sub_section() -> None:
    sub = {
        "id": "s",
        "retrieval": {"graph_expansion": {"enabled": True, "max_hops": 2}},
        "paragraphs": [
            {"id": "p_off", "retrieval": {"graph_expansion": {"enabled": False}}},
            {"id": "p_plain"},
        ],
        "tables": [{"id": "t_one", "retrieval": {"graph_expansion": {"enabled": True, "max_hops": 1}}}],
    }
    assert resolve_graph_policy(sub, paragraph_id="p_off").enabled is False
    assert resolve_graph_policy(sub, paragraph_id="p_plain").max_hops == 2
    assert resolve_graph_policy(sub, table_id="t_one").max_hops == 1
    assert resolve_graph_policy(sub).max_hops == 2


def test_shipped_yaml_policy_is_valid_and_limited_to_3_1_mandates() -> None:
    sections = ROOT / "assets" / "specifications" / "sections"
    on: list[str] = []
    for path in sorted(sections.glob("*.yml")):
        spec = yaml.safe_load(path.read_text(encoding="utf-8"))
        for sub in spec.get("sub_sections", []):
            assert graph_policy_errors(sub) == [], path.name
            for para in sub.get("paragraphs") or []:
                if resolve_graph_policy(sub, paragraph_id=para["id"]).enabled:
                    on.append(f"{path.stem}:{para['id']}")
            for table in sub.get("tables") or []:
                if resolve_graph_policy(sub, table_id=table["id"]).enabled:
                    on.append(f"{path.stem}:{table['id']}")
    assert on, "expected at least one paragraph with graph expansion on"
    assert all(item.startswith("3_1:") for item in on)


# -- Seeds and budget ----------------------------------------------------------


def _match(cid: str, text: str = "x" * 100, **over) -> dict:
    base = {
        "country": "ML",
        "section_id": "3_1",
        "sub_section_id": "sub",
        "retrieval_pass": "paragraph_question",
        "chunk_id": cid,
        "chunk_text": text,
        "paragraph_id": "p1",
        "table_id": None,
    }
    base.update(over)
    return base


def test_unique_seed_chunks_exclude_expansion_and_other_scopes() -> None:
    matches = [
        _match("a"),
        _match("a", paragraph_id="p2"),  # duplicate chunk, later query
        _match("b", retrieval_pass="evidence_tier"),
        _match("c", retrieval_pass="neighbour_expansion"),
        _match("d", retrieval_pass="confirmed_parent"),
        _match("e", retrieval_pass="likely_parent"),
        _match("f", retrieval_pass="graph_expansion"),
        _match("g", country="NE"),
        _match("h", sub_section_id="other"),
    ]
    seeds = unique_seed_chunks(matches, country="ML", section_id="3_1", sub_section_id="sub")
    assert [s["chunk_id"] for s in seeds] == ["a", "b"]
    assert seeds[0]["paragraph_id"] == "p1"  # the first query keeps the chunk


def test_budget_counts_each_unique_seed_once() -> None:
    seeds = unique_seed_chunks(
        [_match("a"), _match("a"), _match("b", "y" * 300)],
        country="ML",
        section_id="3_1",
        sub_section_id="sub",
    )
    assert graph_budget(seeds, 0.5) == 200
    assert graph_budget([], 0.5) == 0


# -- Eligibility ---------------------------------------------------------------

SUB = {
    "id": "sub",
    "retrieval": {
        "chunking_method": "page",
        "evidence_tiers": [
            {"source_types": ["law", "decree"]},
            {"source_types": ["law", "policy"]},
        ],
    },
}


def test_eligibility_where_and_row_check_agree() -> None:
    elig = eligibility_for_sub_section(SUB, country="ML", step_number=2)
    assert elig.source_types == ("law", "decree", "policy")
    where = eligibility_where(elig)
    assert "country = 'ML'" in where
    assert "step_number = 2" in where
    assert "chunking_method = 'page'" in where
    assert "source_type IN ('law', 'decree', 'policy')" in where
    good = {"country": "ML", "step_number": "2", "chunking_method": "page", "source_type": "law"}
    assert is_eligible_row(good, elig)
    for field, bad in [
        ("country", "NE"),
        ("step_number", "3"),
        ("chunking_method", "sheet"),
        ("source_type", "report"),
    ]:
        assert not is_eligible_row({**good, field: bad}, elig), field
    assert not is_eligible_row({**good, "step_number": None}, elig)


def test_quote_in_value_is_escaped() -> None:
    elig = eligibility_for_sub_section({"id": "s"}, country="C'D", step_number=2)
    assert "country = 'C''D'" in eligibility_where(elig)
    assert "source_type" not in eligibility_where(elig)


# -- Ranking, planning, dedupe -------------------------------------------------


def test_order_candidates_puts_ranked_first_and_ignores_strangers() -> None:
    assert order_candidates(["a", "b", "c", "d"], ["c", "zzz", "a"]) == ["c", "a", "b", "d"]
    assert order_candidates(["a", "b"], []) == ["a", "b"]


def _edge(cid: str, seed: str, hop: int = 1, rid: str | None = None) -> GraphEdge:
    return GraphEdge(
        relationship_id=rid or f"r_{cid}",
        subject_entity_id="s",
        object_entity_id="o",
        predicate="responsible_for",
        source_chunk_id=cid,
        document_id="d",
        hop=hop,
        seed_chunk_id=seed,
    )


def _row(cid: str, chars: int, **over) -> dict:
    base = {
        "chunk_id": cid,
        "country": "ML",
        "step_number": "2",
        "chunking_method": "page",
        "source_type": "law",
        "chunk_text": "t" * chars,
    }
    base.update(over)
    return base


ELIG = eligibility_for_sub_section(SUB, country="ML", step_number=2)


def test_present_chunks_are_dropped_before_they_cost_budget() -> None:
    rows = {"a": _row("a", 60), "b": _row("b", 60), "c": _row("c", 60)}
    additions, stats = plan_graph_additions(
        ["a", "b", "c"],
        rows,
        present_ids={"a"},  # already found by another pass
        budget=120,
        seed_refs={},
        eligibility=ELIG,
    )
    assert [a["chunk_id"] for a in additions] == ["b", "c"]
    assert stats["duplicates_dropped"] == 1
    assert stats["added_chars"] == 120


def test_budget_stops_the_plan() -> None:
    rows = {c: _row(c, 50) for c in "abc"}
    additions, stats = plan_graph_additions(
        ["a", "b", "c"], rows, present_ids=set(), budget=120, seed_refs={}, eligibility=ELIG
    )
    assert [a["chunk_id"] for a in additions] == ["a", "b"]
    assert stats["over_budget"] == 1
    none, _ = plan_graph_additions(
        ["a"], rows, present_ids=set(), budget=0, seed_refs={}, eligibility=ELIG
    )
    assert none == []


def test_ineligible_and_missing_rows_are_skipped() -> None:
    rows = {
        "a": _row("a", 10, country="NE"),
        "b": _row("b", 10, source_type="report"),
        "c": _row("c", 10),
    }
    additions, stats = plan_graph_additions(
        ["a", "b", "c", "gone"], rows, present_ids=set(), budget=100, seed_refs={}, eligibility=ELIG
    )
    assert [a["chunk_id"] for a in additions] == ["c"]
    assert stats["ineligible"] == 2
    assert stats["missing_rows"] == 1


def test_addition_keeps_its_real_seed_not_the_first_seed() -> None:
    seeds = [
        _match("s1", paragraph_id="p_first"),
        _match("s2", paragraph_id="p_second", retrieval_pass="evidence_tier", evidence_tier="law"),
    ]
    edges = [_edge("n1", "s2"), _edge("n2", "s1"), _edge("n1", "s1", rid="r_dup")]
    refs = seed_refs_for_chunks(edges, seeds)
    assert refs["n1"]["seed_chunk_id"] == "s2"  # first edge in walk order wins
    assert refs["n1"]["seed_paragraph_id"] == "p_second"
    assert refs["n1"]["evidence_tier"] == "law"
    assert refs["n2"]["seed_chunk_id"] == "s1"
    assert refs["n2"]["seed_paragraph_id"] == "p_first"
    rows = {"n1": _row("n1", 10), "n2": _row("n2", 10)}
    additions, _ = plan_graph_additions(
        ["n1", "n2"], rows, present_ids=set(), budget=100, seed_refs=refs, eligibility=ELIG
    )
    by_id = {a["chunk_id"]: a for a in additions}
    assert by_id["n1"]["seed_paragraph_id"] == "p_second"
    assert by_id["n2"]["seed_chunk_id"] == "s1"


# -- Batch lookups equal the old single lookups --------------------------------


def _ent(eid: str, chunks: list[str]) -> dict:
    return {"entity_id": eid, "canonical_name": eid.upper(), "source_chunk_ids": chunks}


def _rel(rid: str, subj: str, pred: str, obj: str, chunk: str) -> dict:
    return {
        "relationship_id": rid,
        "subject_entity_id": subj,
        "predicate": pred,
        "object_entity_id": obj,
        "source_chunk_id": chunk,
        "document_id": "d1",
    }


ENTITIES = [
    _ent("school", ["c1"]),
    _ent("region", ["c2", "c3"]),
    _ent("ministry", ["c4"]),
    _ent("lonely", ["c5"]),
]
RELS = [
    _rel("r1", "school", "part_of", "region", "c1"),
    _rel("r2", "region", "part_of", "ministry", "c2"),
    _rel("r3", "school", "reports_to", "lonely", "c1"),
]


def test_walk_graph_wrapper_matches_indexed_walk() -> None:
    index = build_graph_index(ENTITIES, RELS)
    for hops in (1, 2):
        old = walk_graph(["c1"], ENTITIES, RELS, max_hops=hops)
        new = walk_graph_indexed(["c1"], index, max_hops=hops)
        assert old == new


def test_parent_batch_matches_the_wrapper() -> None:
    index = build_parent_index(ENTITIES, RELS)
    seeds = ["c1", "c2", "c4", "c5", "nope"]
    batch = confirmed_parent_chunk_ids_batch(seeds, index)
    for seed in seeds:
        assert batch[seed] == confirmed_parent_chunk_ids(seed, ENTITIES, RELS)
    assert batch["c1"] == ["c2", "c3"]
    assert batch["c5"] == []


def test_hierarchy_batch_matches_single_helpers() -> None:
    index = build_parent_index(ENTITIES, RELS)
    chunks = ["c1", "c2", "c4", "c5", "none"]
    batch = hierarchy_ids_for_chunks(chunks, index)
    for cid in chunks:
        eids = entity_ids_for_chunk(cid, ENTITIES)
        assert batch[cid] == (eids, ancestor_entity_ids_for_entities(eids, RELS))
    assert batch["c1"] == (["school"], ["ministry", "region"])


def test_hierarchy_batch_still_raises_on_a_cycle() -> None:
    ents = [_ent("a", ["c1"]), _ent("b", ["c2"])]
    rels = [_rel("r1", "a", "part_of", "b", "c1"), _rel("r2", "b", "part_of", "a", "c2")]
    with pytest.raises(HierarchyCycleError):
        hierarchy_ids_for_chunks(["c1"], build_parent_index(ents, rels))


# -- Notebook wiring -----------------------------------------------------------


def _code(path: str) -> str:
    import json

    nb = json.loads((ROOT / "notebooks" / "50_retrieval" / path).read_text(encoding="utf-8"))
    return "\n".join("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code")


def test_notebook_08_uses_configured_tables_and_separate_flags() -> None:
    code = _code("08_retrieve.ipynb")
    assert "rsrs_dev.parse_docs.gold_retrieval_chunks" not in code
    assert "GOLD_RETRIEVAL_FQN" in code
    assert "load_retrieval_and_generation" in code
    assert "KG_POLICY.graph_expansion" in code
    assert "KG_POLICY.confirmed_parent" in code
    assert "ENABLE_GRAPH_EXPANSION" not in code
    assert "ENABLE_CONFIRMED_PARENT" not in code
    assert "LIKELY_PARENT_MODE" not in code
    assert "GRAPH_MAX_HOPS: int = 1" in code
    assert "graph_policy_errors" in code
    # The parent pass is defined before the graph pass.
    assert code.index("PARENT_CONTEXT_STATS: dict") < code.index("GRAPH_STATS: dict")


def test_notebook_07_gates_hierarchy_enrichment() -> None:
    code = _code("07_prepare_retrieval_chunks.ipynb")
    assert "ENABLE_HIER_ENRICHMENT: bool" in code
    assert "if not ENABLE_HIER_ENRICHMENT:" in code
    assert "hierarchy_ids_for_chunks" in code
    assert "entity_ids_for_chunk(" not in code


_OLD_WORKSPACE_NAMES = ("rsrs_dev", "parse_docs", "rsrs_parse_vector_db")


@pytest.mark.parametrize(
    "name", ["07_prepare_retrieval_chunks.ipynb", "08_retrieve.ipynb"]
)
def test_retrieval_notebooks_have_no_old_workspace_names(name: str) -> None:
    code = _code(name)
    for old in _OLD_WORKSPACE_NAMES:
        assert old not in code, f"{name} still names {old!r} in code"


@pytest.mark.parametrize(
    "name", ["07_prepare_retrieval_chunks.ipynb", "08_retrieve.ipynb"]
)
def test_retrieval_notebooks_find_repo_through_volume_copy(name: str) -> None:
    code = _code(name)
    assert "DATABRICKS_PROJECT_ROOT" in code
    assert "registry.yml" in code


def test_setup_names_new_endpoint_and_schema_scoped_index() -> None:
    text = (ROOT / "setup.py").read_text(encoding="utf-8")
    assert 'VECTOR_SEARCH_ENDPOINT      = "gfdrr_sirs_vector_db"' in text
    assert 'f"{CATALOG}.{SCHEMA}.qwen3_0_6b_v3"' in text
    for old in _OLD_WORKSPACE_NAMES:
        assert old not in text


def test_notebook_07_creates_index_and_skips_missing_probe_documents() -> None:
    code = _code("07_prepare_retrieval_chunks.ipynb")
    assert "ENABLE_INDEX_CREATION_FALLBACK: bool = True" in code
    assert "gold_has_probe_documents" in code


def test_notebook_08_uses_spark_sql_and_not_warehouses() -> None:
    code = _code("08_retrieve.ipynb")
    assert "w.warehouses" not in code
    assert "statement_execution" not in code
    assert "WorkspaceClient" not in code
    assert "spark.sql(" in code
    assert "_sql_rows(" in code


def test_notebook_08_reads_countries_table_and_writes_to_volume_on_cluster() -> None:
    code = _code("08_retrieve.ipynb")
    assert "_load_countries_from_table" in code
    assert "TABLE_REF_COUNTRIES" in code
    assert "PATH_GOLD_ARTIFACTS" in code
    assert "DATABRICKS_RUNTIME_VERSION" in code
