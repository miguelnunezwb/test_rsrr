"""Tests for the v3 ontology, step routing, and Stage A call counts.

A counting fake stands in for the model, so no test makes a real call.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from linkkg_fakes import CountingCaller  # noqa: F401  (shared fake, imported for parity)
from rsrs.linkkg.config import ProjectProfile
from rsrs.linkkg.ontology import (
    ENTITIES_FILENAME,
    STEP_COLUMNS,
    Ontology,
    load_ontology,
    parse_ontology_text,
    parse_strict_bool,
    selection_fingerprint,
)
from rsrs.linkkg.provenance import build_provenance
from rsrs.linkkg.stage_a import (
    build_stage_a_request,
    build_stage_a_requests,
    plan_stage_a,
    route_document,
    stage_a_eligible_rows,
)

ROOT = Path(__file__).resolve().parents[2]
ACTOR = "1. Institutional Actor"
HEADER = (
    "entity_category,entity_sub_category,entity,optional_labels,"
    "optional_definition,extract_step_2,extract_step_3,extract_step_4\n"
)


def _csv(*rows: str) -> str:
    return HEADER + "\n".join(rows) + "\n"


def _profile() -> ProjectProfile:
    return ProjectProfile(
        administrative_levels=("National",),
        source_language="fr",
        output_language="en",
        locale_component="fr_rsrs",
        project_name="demo",
    )


def _prov(prompt_id: str):
    return build_provenance(
        prompt_id=prompt_id,
        prompt_fingerprint="pf",
        project_context_fingerprint="pc",
        locale_fingerprint="lf",
        model="test-model",
        reasoning_effort="low",
        ontology_fingerprint="",
        predicate_fingerprint="pr",
        input_table_version="v0",
    )


def _chunks(step: object, n: int) -> list[dict]:
    return [
        {
            "chunk_id": f"c{step}-{i}",
            "document_id": "d1",
            "country": "ML",
            "step_number": step,
            "chunk_text": f"Le Ministère numéro {i}.",
        }
        for i in range(n)
    ]


# -- Ontology strictness -------------------------------------------------------


def test_v3_file_loads_with_all_step_columns() -> None:
    onto = load_ontology(ROOT)
    assert onto.path.name == ENTITIES_FILENAME == "20261116_parse_entities_v3.csv"
    assert onto.rows
    for step in STEP_COLUMNS:
        assert any(r.enabled_for_step(step) for r in onto.rows)


@pytest.mark.parametrize("bad", ["false", "TRUE", "yes", "1", "", " ", "None"])
def test_flag_must_be_exactly_true_or_false(bad: str) -> None:
    raw = _csv(f"1. Institutional Actor,Institution or public body,Ministry,,,{bad},True,True")
    with pytest.raises(ValueError, match="extract_step_2"):
        parse_ontology_text(raw, Path("x.csv"))


def test_python_bool_of_false_text_is_never_used() -> None:
    assert parse_strict_bool("False", row=2, column="c") is False
    assert parse_strict_bool(" True ", row=2, column="c") is True
    with pytest.raises(ValueError):
        parse_strict_bool(None, row=2, column="c")


def test_missing_step_column_is_an_error() -> None:
    raw = "entity_category,entity_sub_category,entity,extract_step_2\nA,B,C,True\n"
    with pytest.raises(ValueError, match="extract_step_3"):
        parse_ontology_text(raw, Path("x.csv"))


def test_repeated_row_with_same_flags_is_kept_once_but_conflict_raises() -> None:
    same = _csv(
        "1. Institutional Actor,Body,Ministry,,,True,True,True",
        "1. Institutional Actor,Body,Ministry,,,True,True,True",
    )
    assert len(parse_ontology_text(same, Path("x.csv")).rows) == 1
    clash = _csv(
        "1. Institutional Actor,Body,Ministry,,,True,True,True",
        "1. Institutional Actor,Body,Ministry,,,False,True,True",
    )
    with pytest.raises(ValueError, match="repeat"):
        parse_ontology_text(clash, Path("x.csv"))


def test_enabled_for_step_rejects_unknown_step() -> None:
    onto = parse_ontology_text(
        _csv("1. Institutional Actor,Body,Ministry,,,True,False,True"), Path("x.csv")
    )
    row = onto.rows[0]
    assert row.enabled_for_step(2) and not row.enabled_for_step(3) and row.enabled_for_step(4)
    with pytest.raises(ValueError):
        row.enabled_for_step(5)


def test_for_step_view_keeps_only_enabled_rows_and_changes_the_fingerprint() -> None:
    onto = parse_ontology_text(
        _csv(
            "1. Institutional Actor,Body,Ministry,,,True,False,True",
            "1. Institutional Actor,Body,Agency,,,False,True,True",
            "2. Governing Instrument,Law,Decree,,,True,True,True",
        ),
        Path("x.csv"),
    )
    step2 = onto.for_step(2)
    step3 = onto.for_step(3)
    assert [r.entity for r in step2.rows] == ["Ministry", "Decree"]
    assert [r.entity for r in step3.rows] == ["Agency", "Decree"]
    assert selection_fingerprint(step2.rows) != selection_fingerprint(step3.rows)
    only_actors = onto.for_step(2, ["1"])
    assert [r.entity for r in only_actors.rows] == ["Ministry"]


# -- Step routing --------------------------------------------------------------


@pytest.mark.parametrize(
    "value,step,section",
    [(2, 2, 3), ("3", 3, 4), (4.0, 4, 5), (" 2 ", 2, 3)],
)
def test_supported_steps_route_to_a_report_section(value, step, section) -> None:
    route = route_document(value)
    assert route.ok and route.step_number == step and route.section == section
    assert route.column == STEP_COLUMNS[step]


@pytest.mark.parametrize("value", [None, float("nan"), "", "two", 1, 5, "5", 2.5])
def test_bad_steps_do_not_route(value) -> None:
    route = route_document(value)
    assert not route.ok
    assert route.diagnostic


# -- Stage A call counts -------------------------------------------------------


def _onto() -> Ontology:
    return parse_ontology_text(
        _csv(
            "1. Institutional Actor,Body,Ministry,,,True,True,True",
            "1. Institutional Actor,Body,Agency,,,True,False,True",
            "1. Institutional Actor,Role,Director,,,True,True,False",
            "2. Governing Instrument,Law,Decree,,,True,True,True",
            "3. Program / Project,Program,Plan,,,False,True,True",
            "6. Responsibility Concept,Duty,Mandate,,,True,True,True",
            "10. Infrastructure Attribute / Condition,Physical or design characteristic,Condition,,,True,True,True",
        ),
        Path("x.csv"),
    )


def _build(chunks, numbers):
    return build_stage_a_requests(
        chunks,
        ontology=_onto(),
        category_numbers=numbers,
        project_profile=_profile(),
        provenance_for=_prov,
    )


def test_actors_only_makes_one_request_per_pack_of_four_chunks() -> None:
    requests, plan = _build(_chunks(2, 7), ["1"])
    assert len(requests) == 2  # packs of 4 and 3
    assert plan.total_calls == 2
    assert plan.source_chunks == 7
    assert plan.pack_size_distribution == {4: 1, 3: 1}
    assert {r.entity_category for r in requests} == {ACTOR}


def test_sibling_types_share_one_request_per_chunk_and_category() -> None:
    requests, _ = _build(_chunks(2, 1), ["1"])
    payload = requests[0].user_payload
    # Ministry, Agency, and Director sit in one request, grouped by subcategory.
    assert set(payload["types"]) == {"Body", "Role"}
    assert payload["types"]["Body"] == ["Ministry", "Agency"]


def test_step_filter_changes_the_types_offered_and_the_request_key_material() -> None:
    step2, _ = _build(_chunks(2, 1), ["1"])
    step3, _ = _build(_chunks(3, 1), ["1"])
    assert step2[0].user_payload["types"]["Body"] == ["Ministry", "Agency"]
    assert step3[0].user_payload["types"]["Body"] == ["Ministry"]
    assert step2[0].selection_fingerprint != step3[0].selection_fingerprint


def test_category_with_no_enabled_type_gets_no_call() -> None:
    # Programs are off at step 2, so a step 2 chunk makes no program call.
    requests, plan = _build(_chunks(2, 3), ["3"])
    assert requests == []
    assert plan.total_calls == 0
    assert (2, "3. Program / Project") in plan.empty_categories
    requests4, plan4 = _build(_chunks(4, 3), ["3"])
    assert len(requests4) == 1 and plan4.total_calls == 1


def test_pilot_four_counts_by_step() -> None:
    chunks = _chunks(2, 5) + _chunks(3, 4) + _chunks(4, 2)
    requests, plan = _build(chunks, ["1", "2", "3", "6"])
    # Step 2: 5 chunks make packs of 4 and 1. Actors, instruments, and
    # concepts are on (no programs), so 3 categories x 2 packs.
    # Step 3: 4 chunks make one pack. Four categories x 1 pack.
    # Step 4: 2 chunks make one pack. Four categories x 1 pack.
    assert plan.total_calls == 3 * 2 + 4 * 1 + 4 * 1
    assert len(requests) == plan.total_calls
    assert plan.chunks_by_step == {2: 5, 3: 4, 4: 2}


def test_property_category_has_no_request_and_is_listed_outside_coverage() -> None:
    requests, plan = _build(_chunks(2, 2), ["1", "10"])
    assert {r.entity_category for r in requests} == {ACTOR}
    assert plan.outside_coverage[2] == [
        "10. Infrastructure Attribute / Condition/Condition"
    ]
    with pytest.raises(ValueError):
        build_stage_a_request(
            chunk=_chunks(2, 1)[0],
            entity_category="10. Infrastructure Attribute / Condition",
            ontology=_onto(),
            project_profile=_profile(),
            provenance_base=_prov("x"),
            step_number=2,
        )


def test_chunk_with_bad_step_is_skipped_with_a_reason() -> None:
    chunks = _chunks(2, 1) + _chunks(None, 1) + _chunks(7, 1)
    requests, plan = _build(chunks, ["1"])
    assert len(requests) == 1
    assert len(plan.skipped_chunks) == 2
    assert all(reason for _, reason in plan.skipped_chunks)
    assert "skipped chunks" in plan.format()


def test_plan_counts_match_requests_and_need_no_prompts() -> None:
    chunks = _chunks(3, 6)
    plan = plan_stage_a(chunks, _onto(), ["1", "2"])
    requests, _ = _build(chunks, ["1", "2"])
    assert plan.total_calls == len(requests) == 4  # 2 categories x packs of 4 and 2


def test_eligible_rows_respect_the_step_flag() -> None:
    onto = _onto()
    names = lambda step: [r.entity for r in stage_a_eligible_rows(onto, ACTOR, step)]  # noqa: E731
    assert names(2) == ["Ministry", "Agency", "Director"]
    assert names(3) == ["Ministry", "Director"]
    assert names(4) == ["Ministry", "Agency"]
    assert names(None) == ["Ministry", "Agency", "Director"]


# -- No notebook rewrites parsed chunk text ------------------------------------

WRITE_PATTERNS = [
    r"saveAsTable\([^)]*SILVER_CHUNKED",
    r"insertInto\([^)]*SILVER_CHUNKED",
    r"writeTo\([^)]*SILVER_CHUNKED",
    r"(INSERT INTO|MERGE INTO|DELETE FROM|UPDATE|TRUNCATE TABLE|DROP TABLE)\s+[^\n]*SILVER_CHUNKED",
    r"(INSERT INTO|MERGE INTO|DELETE FROM|UPDATE|TRUNCATE TABLE|DROP TABLE)\s+[^\n]*silver_docs_chunked",
]


def test_linkkg_notebooks_never_write_silver_docs_chunked() -> None:
    nb_dir = ROOT / "notebooks" / "40_linkkg"
    checked = 0
    for path in sorted(nb_dir.glob("06[abcd]_*.ipynb")):
        nb = json.loads(path.read_text(encoding="utf-8"))
        # Skip comments and print lines. A message may name a table it never writes.
        lines = "\n".join(
            "".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"
        ).splitlines()
        code = "\n".join(
            ln for ln in lines if not ln.lstrip().startswith(("#", "print("))
        )
        checked += 1
        for pattern in WRITE_PATTERNS:
            assert not re.search(pattern, code, re.I), f"{path.name} matches {pattern}"
    assert checked == 4


def _notebook_code(name: str) -> str:
    path = next((ROOT / "notebooks" / "40_linkkg").glob(f"{name}_*.ipynb"))
    nb = json.loads(path.read_text(encoding="utf-8"))
    return "\n".join("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code")


def test_stage_c_notebook_makes_no_model_call_and_06d_reads_ledgers_safely() -> None:
    c = _notebook_code("06c")
    assert "ai_query" not in c
    assert "ServingCaller" not in c
    assert "build_local_ledger" in c
    d = _notebook_code("06d")
    assert "usable_ledger" in d
    assert 'COUNTRY_FILTER = "GN"' in d
    assert 'CATEGORY_PRESET = "all_supported"' in d
    assert "DATABRICKS_PROJECT_ROOT" in d
    for name in ("06b", "06c", "06d"):
        assert "check_category_agreement" in _notebook_code(name), name


# -- Four-chunk packing: categories and the Niger call counts -------------------

from linkkg_fakes import stage_a_chunks, stage_a_jobs, stage_a_ontology  # noqa: E402

# Chunks per document in the Niger inventory (210 chunks over six documents).
NIGER_CHUNKS_PER_DOCUMENT = (51, 49, 38, 33, 25, 14)


def _niger_inventory() -> list[dict]:
    chunks: list[dict] = []
    for index, count in enumerate(NIGER_CHUNKS_PER_DOCUMENT):
        chunks.extend(stage_a_chunks(f"niger-doc-{index}", count, step=2))
    return chunks


def test_categories_are_never_combined_in_one_pack() -> None:
    chunks = stage_a_chunks("d1", 5)
    jobs, plan, _ = stage_a_jobs(chunks, numbers=("1", "2"))
    assert plan.calls_by_category == {ACTOR: 2, "2. Governing Instrument": 2}
    for job in jobs:
        assert job.request.user_payload["entity_category"] == job.request.entity_category
        assert set(job.request.user_payload["types"]) <= (
            {"Body", "Role"} if job.request.entity_category == ACTOR else {"Law"}
        )
    per_category = {}
    for job in jobs:
        per_category.setdefault(job.request.entity_category, []).append(job.chunk_ids)
    assert per_category[ACTOR] == per_category["2. Governing Instrument"]


def test_pack_offers_only_types_enabled_for_its_step() -> None:
    step3, _, _ = stage_a_jobs(stage_a_chunks("d1", 4, step=3))
    step2, _, _ = stage_a_jobs(stage_a_chunks("d1", 4, step=2))
    assert step3[0].request.user_payload["types"]["Body"] == ["Ministry"]
    assert step2[0].request.user_payload["types"]["Body"] == ["Ministry", "Agency"]
    assert "Agency" in step3[0].disabled_types
    assert "Agency" not in step2[0].disabled_types


def test_niger_inventory_actors_only_makes_56_packed_calls_not_210() -> None:
    chunks = _niger_inventory()
    assert len(chunks) == 210
    plan = plan_stage_a(chunks, load_ontology(ROOT), ["1"])
    assert plan.source_chunks == 210
    assert plan.total_calls == plan.pack_count == 56
    # A pack never crosses a document, so 56 is more than ceil(210 / 4) = 53.
    assert sum(-(-n // 4) for n in NIGER_CHUNKS_PER_DOCUMENT) == 56
    assert plan.pack_size_distribution == {4: 50, 3: 1, 2: 2, 1: 3}
    assert "total packs (scheduled calls): 56" in plan.format()


def test_niger_inventory_pilot_four_makes_224_packed_calls_not_840() -> None:
    plan = plan_stage_a(_niger_inventory(), load_ontology(ROOT), ["1", "2", "3", "6"])
    assert plan.total_calls == 224
    assert len(plan.calls_by_category) == 4
    assert set(plan.calls_by_category.values()) == {56}


def test_batch_size_is_not_part_of_the_call_plan() -> None:
    # Only the pack size changes the number of calls.
    chunks = _niger_inventory()
    onto = load_ontology(ROOT)
    assert plan_stage_a(chunks, onto, ["1"], pack_size=4).total_calls == 56
    assert plan_stage_a(chunks, onto, ["1"], pack_size=1).total_calls == 210
