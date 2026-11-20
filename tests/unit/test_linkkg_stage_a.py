"""Unit tests for LINK-KG Stage A request building, validation, and dedupe.

Step 1: author-only. Do not execute pytest as part of Step 1.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from rsrs.linkkg.config import ProjectProfile
from rsrs.linkkg.ontology import Ontology, OntologyRow
from rsrs.linkkg.provenance import build_provenance, mention_id
from rsrs.linkkg.records import Mention, Provenance
from rsrs.linkkg.stage_a import (
    build_stage_a_request,
    dedupe_overlap_mentions,
    normalize_span_text,
    validate_mentions,
)


CAT_ACTOR = "1. Institutional Actor"
SUB_INSTITUTION = "Institution or public body"
CAT_PROPERTY = "10. Infrastructure Attribute / Condition"
SUB_PROPERTY = "Physical or design characteristic"
CAT_EXCLUDED = "12. Stakeholder / Beneficiary"
SUB_EXCLUDED = "Individual stakeholder"


def _ontology() -> Ontology:
    rows = (
        OntologyRow(
            entity_category=CAT_ACTOR,
            entity_sub_category=SUB_INSTITUTION,
            entity="Ministry",
            optional_labels="",
            optional_definition="",
            processing_mode="identity",
        ),
        OntologyRow(
            entity_category=CAT_ACTOR,
            entity_sub_category="Individual role",
            entity="Government Official",
            optional_labels="",
            optional_definition="",
            processing_mode="identity",
        ),
        OntologyRow(
            entity_category=CAT_PROPERTY,
            entity_sub_category=SUB_PROPERTY,
            entity="Condition",
            optional_labels="",
            optional_definition="",
            processing_mode="property",
        ),
        OntologyRow(
            entity_category=CAT_EXCLUDED,
            entity_sub_category=SUB_EXCLUDED,
            entity="Student",
            optional_labels="",
            optional_definition="",
            processing_mode="excluded",
        ),
    )
    return Ontology(rows=rows, fingerprint="test-ontology-fp", path=Path("."))


def _prov(**kwargs) -> Provenance:
    base = dict(
        prompt_id="base",
        prompt_fingerprint="pfp",
        project_context_fingerprint="pcfp",
        locale_fingerprint="lfp",
        model="test-model",
        reasoning_effort="low",
        ontology_fingerprint="",
        predicate_fingerprint="pred",
        input_table_version="v0",
    )
    base.update(kwargs)
    return build_provenance(**base)


def _mention(
    *,
    chunk_id: str = "chunk-1",
    document_id: str = "doc-1",
    surface_text: str,
    char_start: int,
    char_end: int,
    entity_category: str = CAT_ACTOR,
    entity_sub_category: str = SUB_INSTITUTION,
    processing_mode: str = "identity",
    confidence: float = 0.9,
    mention_kind: str = "full_proper_name",
) -> Mention:
    mid = mention_id(chunk_id, char_start, char_end, surface_text)
    return Mention(
        mention_id=mid,
        chunk_id=chunk_id,
        document_id=document_id,
        country="ML",
        surface_text=surface_text,
        char_start=char_start,
        char_end=char_end,
        entity_category=entity_category,
        entity_sub_category=entity_sub_category,
        processing_mode=processing_mode,
        mention_kind=mention_kind,
        description="test",
        confidence=confidence,
        reason_code="exact_name",
        provenance=_prov(),
    )


# ---------------------------------------------------------------------------
# build_stage_a_request
# ---------------------------------------------------------------------------


def test_build_stage_a_request_selects_prompt_and_payload() -> None:
    ontology = _ontology()
    profile = ProjectProfile(
        administrative_levels=("National", "Regional"),
        source_language="fr",
        output_language="en",
        locale_component="fr_rsrs",
        project_name="demo",
    )
    chunk = {
        "chunk_id": "c1",
        "document_id": "d1",
        "country": "ML",
        "source_title": "Décret",
        "page_start": 2,
        "chunk_order": 3,
        "chunk_char_start": 100,
        "chunk_text": "Le Ministère de l'Éducation nationale.",
    }
    req = build_stage_a_request(
        chunk=chunk,
        entity_category=CAT_ACTOR,
        ontology=ontology,
        project_profile=profile,
        provenance_base=_prov(),
    )
    assert req.prompt_id == "linkkg.stage_a.actors"
    assert req.processing_mode == "identity"
    assert req.chunk_id == "c1"
    assert req.document_id == "d1"
    assert SUB_INSTITUTION in req.allowed_sub_categories
    assert "Individual role" in req.allowed_sub_categories
    payload = req.user_payload
    assert payload["entity_category"] == CAT_ACTOR
    assert payload["passages"] == [
        {"chunk_id": chunk["chunk_id"], "chunk_text": chunk["chunk_text"]}
    ]
    # Compact payload: no repeated metadata and no category or mode fields.
    assert set(payload) == {"document_id", "entity_category", "types", "passages"}
    assert req.chunk_ids == ("c1",)
    assert "Ministry" in str(payload["types"][SUB_INSTITUTION])
    assert req.selection_fingerprint
    assert req.provenance.prompt_id == "linkkg.stage_a.actors"


@pytest.mark.parametrize(
    "category",
    [CAT_PROPERTY, CAT_EXCLUDED],
)
def test_build_stage_a_request_rejects_categories_10_and_12(category: str) -> None:
    with pytest.raises(ValueError, match="no Stage A entity prompt"):
        build_stage_a_request(
            chunk={"chunk_id": "c1", "document_id": "d1", "chunk_text": "x"},
            entity_category=category,
            ontology=_ontology(),
            project_profile=ProjectProfile(),
            provenance_base=_prov(),
        )


# ---------------------------------------------------------------------------
# validate_mentions
# ---------------------------------------------------------------------------


def test_validate_mentions_accepts_valid_span() -> None:
    text = "Le Ministère de l'Éducation nationale applique le décret."
    surface = "Ministère de l'Éducation nationale"
    start = text.index(surface)
    end = start + len(surface)
    m = _mention(surface_text=surface, char_start=start, char_end=end)
    out = validate_mentions([m], text, _ontology())
    assert len(out) == 1
    assert out[0].surface_text == surface
    assert out[0].surface_text == text[start:end]


def test_normalize_span_text_folds_curly_apostrophe() -> None:
    assert normalize_span_text("l\u2019Éducation") == normalize_span_text("l'Éducation")


def test_validate_mentions_accepts_curly_vs_ascii_apostrophe() -> None:
    text = "La Cellule d\u2019Appui à la Décentralisation"
    surface = "Cellule d'Appui à la Décentralisation"
    start = text.index("Cellule")
    end = start + len("Cellule d\u2019Appui à la Décentralisation")
    m = _mention(surface_text=surface, char_start=start, char_end=end)
    reject_counts: dict[str, int] = {}
    out = validate_mentions([m], text, _ontology(), reject_counts=reject_counts)
    assert len(out) == 1
    assert reject_counts == {}


def test_validate_mentions_recovers_wrong_offsets() -> None:
    text = "Le Ministère de l'Éducation nationale applique le décret."
    surface = "Ministère de l'Éducation nationale"
    # Wrong offsets for the claimed surface; surface is still in the chunk.
    m = _mention(
        surface_text=surface,
        char_start=0,
        char_end=5,
    )
    reject_counts: dict[str, int] = {}
    out = validate_mentions([m], text, _ontology(), reject_counts=reject_counts)
    assert len(out) == 1
    assert out[0].surface_text == surface
    assert text[out[0].char_start : out[0].char_end] == surface
    assert reject_counts.get("span_recovered") == 1
    assert reject_counts.get("bad_span") is None


def test_validate_mentions_rejects_surface_absent_from_chunk() -> None:
    text = "Le Ministère de l'Éducation nationale applique le décret."
    m = _mention(
        surface_text="Ministry of National Education",
        char_start=0,
        char_end=5,
    )
    reject_counts: dict[str, int] = {}
    assert validate_mentions([m], text, _ontology(), reject_counts=reject_counts) == []
    assert reject_counts.get("bad_span") == 1
    assert reject_counts.get("span_recovered") is None


def test_validate_mentions_recovers_curly_apostrophe_with_bad_offsets() -> None:
    text = "La Cellule d\u2019Appui à la Décentralisation (CAD/DE)."
    surface = "Cellule d'Appui à la Décentralisation (CAD/DE)"
    m = _mention(surface_text=surface, char_start=0, char_end=3)
    reject_counts: dict[str, int] = {}
    out = validate_mentions([m], text, _ontology(), reject_counts=reject_counts)
    assert len(out) == 1
    assert reject_counts.get("span_recovered") == 1
    assert normalize_span_text(
        text[out[0].char_start : out[0].char_end]
    ) == normalize_span_text(surface)


def test_validate_mentions_exact_offsets_no_recovery_count() -> None:
    text = "Le Ministère de l'Éducation nationale applique le décret."
    surface = "Ministère de l'Éducation nationale"
    start = text.index(surface)
    end = start + len(surface)
    m = _mention(surface_text=surface, char_start=start, char_end=end)
    reject_counts: dict[str, int] = {}
    out = validate_mentions([m], text, _ontology(), reject_counts=reject_counts)
    assert len(out) == 1
    assert reject_counts == {}


def test_validate_mentions_rejects_mutated_surface_mismatch() -> None:
    text = "Le Ministère de l'Éducation nationale."
    surface = "Ministère de l'Éducation nationale"
    start = text.index(surface)
    end = start + len(surface)
    # Anglicized / rewritten surface must not pass even at the right offsets.
    m = _mention(
        surface_text="Ministry of National Education",
        char_start=start,
        char_end=end,
    )
    assert validate_mentions([m], text, _ontology()) == []


def test_validate_mentions_rejects_categories_10_and_12() -> None:
    text = "L'école est en mauvais état pour les élèves."
    prop_surface = "mauvais état"
    prop_start = text.index(prop_surface)
    prop = _mention(
        surface_text=prop_surface,
        char_start=prop_start,
        char_end=prop_start + len(prop_surface),
        entity_category=CAT_PROPERTY,
        entity_sub_category=SUB_PROPERTY,
        processing_mode="property",
    )
    excl_surface = "élèves"
    excl_start = text.index(excl_surface)
    excl = _mention(
        surface_text=excl_surface,
        char_start=excl_start,
        char_end=excl_start + len(excl_surface),
        entity_category=CAT_EXCLUDED,
        entity_sub_category=SUB_EXCLUDED,
        processing_mode="excluded",
    )
    assert validate_mentions([prop, excl], text, _ontology()) == []


def test_validate_mentions_rejects_mode_mismatch_and_unknown_pair() -> None:
    text = "Le Ministère agit."
    surface = "Ministère"
    start = text.index(surface)
    end = start + len(surface)
    bad_mode = _mention(
        surface_text=surface,
        char_start=start,
        char_end=end,
        processing_mode="hybrid",  # category is identity
    )
    bad_pair = _mention(
        surface_text=surface,
        char_start=start,
        char_end=end,
        entity_sub_category="Not A Real Subcategory",
    )
    assert validate_mentions([bad_mode, bad_pair], text, _ontology()) == []


# ---------------------------------------------------------------------------
# dedupe_overlap_mentions
# ---------------------------------------------------------------------------


def test_dedupe_overlap_by_position_keeps_longer_span() -> None:
    """Overlapping spans at the same chunk position: keep longer / higher conf."""
    short = _mention(
        surface_text="Ministère",
        char_start=3,
        char_end=12,
        confidence=0.95,
    )
    longer = _mention(
        surface_text="Ministère de l'Éducation",
        char_start=3,
        char_end=27,
        confidence=0.8,
    )
    out = dedupe_overlap_mentions([short, longer])
    assert len(out) == 1
    assert out[0].surface_text == "Ministère de l'Éducation"


def test_dedupe_exact_position_keeps_higher_confidence() -> None:
    base = _mention(
        surface_text="Ministère",
        char_start=3,
        char_end=12,
        confidence=0.5,
    )
    low = replace(base, confidence=0.4)
    high = replace(base, confidence=0.99)
    out = dedupe_overlap_mentions([low, high])
    assert len(out) == 1
    assert out[0].confidence == 0.99


def test_same_surface_different_offsets_kept() -> None:
    """Repeated surface text at distinct offsets must stay distinct."""
    first = _mention(
        surface_text="ministère",
        char_start=3,
        char_end=12,
        confidence=0.9,
    )
    second = _mention(
        surface_text="ministère",
        char_start=40,
        char_end=49,
        confidence=0.85,
    )
    out = dedupe_overlap_mentions([first, second])
    assert len(out) == 2
    offsets = {(m.char_start, m.char_end) for m in out}
    assert offsets == {(3, 12), (40, 49)}


def test_dedupe_does_not_collapse_across_chunks_by_surface() -> None:
    """Same surface in different chunks is not merged by text alone."""
    a = _mention(
        chunk_id="chunk-a",
        surface_text="Ministère",
        char_start=0,
        char_end=9,
    )
    b = _mention(
        chunk_id="chunk-b",
        surface_text="Ministère",
        char_start=0,
        char_end=9,
    )
    out = dedupe_overlap_mentions([a, b])
    assert len(out) == 2


# ---------------------------------------------------------------------------
# Four-chunk packing: pack building, response checks, and flattening
# ---------------------------------------------------------------------------

import json  # noqa: E402

from linkkg_fakes import (  # noqa: E402
    MINISTRY_TEXT,
    packed_answer,
    stage_a_chunks,
    stage_a_jobs,
)
from rsrs.linkkg.responses import (  # noqa: E402
    STATUS_EMPTY,
    STATUS_PARSE_FAILED,
    STATUS_SUCCESS,
    InMemoryResponseStore,
)
from rsrs.linkkg.stage_a import STAGE_A_PACK_SIZE, pack_chunks  # noqa: E402
from rsrs.linkkg.stage_a_run import (  # noqa: E402
    PackedResponseError,
    classify_packed_response,
    collect_stage_a,
    parse_packed_response,
    response_from_ai_query,
)


def _pack_sizes(jobs) -> list[int]:
    return [len(j.chunk_ids) for j in jobs]


def _job_for(chunks=None, **kwargs):
    jobs, _plan, onto = stage_a_jobs(chunks or stage_a_chunks("d1", 2), **kwargs)
    return jobs[0], onto


def _raw(answer: dict) -> str:
    return json.dumps(answer, ensure_ascii=False)


def test_pack_size_constant_is_four() -> None:
    assert STAGE_A_PACK_SIZE == 4


def test_nine_adjacent_chunks_make_packs_of_four_four_one() -> None:
    jobs, plan, _ = stage_a_jobs(stage_a_chunks("d1", 9))
    assert _pack_sizes(jobs) == [4, 4, 1]
    assert plan.pack_size_distribution == {4: 2, 1: 1}
    assert [j.chunk_ids for j in jobs] == [
        ("d1-c0", "d1-c1", "d1-c2", "d1-c3"),
        ("d1-c4", "d1-c5", "d1-c6", "d1-c7"),
        ("d1-c8",),
    ]


def test_two_documents_with_three_chunks_each_never_share_a_pack() -> None:
    chunks = stage_a_chunks("d1", 3) + stage_a_chunks("d2", 3)
    jobs, _, _ = stage_a_jobs(chunks)
    assert _pack_sizes(jobs) == [3, 3]
    for job in jobs:
        assert len({cid.split("-")[0] for cid in job.chunk_ids}) == 1
        assert {p["chunk_id"].split("-")[0] for p in job.request.passages} == {
            job.request.document_id
        }


def test_chunks_from_different_steps_are_never_packed_together() -> None:
    chunks = stage_a_chunks("d1", 2, step=2) + [
        {**c, "chunk_id": c["chunk_id"] + "-s3"} for c in stage_a_chunks("d1", 2, step=3)
    ]
    jobs, _, _ = stage_a_jobs(chunks)
    assert sorted(_pack_sizes(jobs)) == [2, 2]
    assert {j.request.step_number for j in jobs} == {2, 3}
    for job in jobs:
        steps = {c["step_number"] for c in chunks if c["chunk_id"] in job.chunk_ids}
        assert steps == {job.request.step_number}


def test_order_and_request_keys_are_deterministic() -> None:
    chunks = stage_a_chunks("d1", 6) + stage_a_chunks("d2", 5)
    first, _, _ = stage_a_jobs(chunks)
    shuffled = list(reversed(chunks))
    second, _, _ = stage_a_jobs(shuffled)
    by_ids = lambda jobs: {j.chunk_ids: j.request_key for j in jobs}  # noqa: E731
    assert by_ids(first) == by_ids(second)
    again, _, _ = stage_a_jobs(chunks)
    assert [j.request_key for j in first] == [j.request_key for j in again]


def test_pack_chunks_orders_by_chunk_order_then_page_then_char_start() -> None:
    chunks = [
        {"chunk_id": "a", "chunk_order": 2},
        {"chunk_id": "b", "chunk_order": 1, "page_start": 9},
        {"chunk_id": "c", "chunk_order": 1, "page_start": 2, "chunk_char_start": 50},
        {"chunk_id": "d", "chunk_order": 1, "page_start": 2, "chunk_char_start": 10},
        {"chunk_id": "e"},
    ]
    packs = pack_chunks(chunks, 4)
    assert [[c["chunk_id"] for c in p] for p in packs] == [["e", "d", "c", "b"], ["a"]]
    with pytest.raises(ValueError):
        pack_chunks(chunks, 0)


def test_request_lists_types_once_and_all_passages_in_order() -> None:
    job, _ = _job_for(stage_a_chunks("d1", 3))
    payload = job.request.user_payload
    assert set(payload) == {"document_id", "entity_category", "types", "passages"}
    assert [p["chunk_id"] for p in payload["passages"]] == ["d1-c0", "d1-c1", "d1-c2"]
    assert json.dumps(payload, ensure_ascii=False).count("Ministry") == 1


def test_valid_packed_response_flattens_to_mentions_with_original_ids_and_offsets() -> None:
    chunks = stage_a_chunks("d1", 3)
    job, onto = _job_for(chunks)
    store = InMemoryResponseStore()
    answer = packed_answer(job, {"d1-c0": [MINISTRY_TEXT], "d1-c2": [MINISTRY_TEXT]})
    store.put(response_from_ai_query(job, _raw(answer), None, model="m"))
    collected = collect_stage_a(
        [job], store, onto, provenance_for_job=lambda j: _prov()
    )
    mentions = collected.mentions_by_document["d1"]
    assert [m.chunk_id for m in mentions] == ["d1-c0", "d1-c2"]
    for m in mentions:
        text = job.chunk_texts[m.chunk_id]
        assert text[m.char_start : m.char_end] == MINISTRY_TEXT
        assert m.document_id == "d1" and m.country == "NE"
        assert m.entity_category == CAT_ACTOR and m.ontology_entity == "Ministry"
    assert collected.expected_units == {"d1": 1}
    assert collected.done_units == {"d1": 1}


def test_passage_without_mentions_is_an_explicit_empty_result() -> None:
    job, _ = _job_for(stage_a_chunks("d1", 4))
    answer = packed_answer(job, {"d1-c1": [MINISTRY_TEXT]})
    parsed = parse_packed_response(_raw(answer), job)
    assert list(parsed) == list(job.chunk_ids)
    assert parsed["d1-c0"] == [] and parsed["d1-c2"] == [] and parsed["d1-c3"] == []
    assert len(parsed["d1-c1"]) == 1
    status, _, error = classify_packed_response(_raw(answer), job)
    assert status == STATUS_SUCCESS and error == ""


def test_four_explicit_empty_passages_are_a_valid_empty_response() -> None:
    job, _ = _job_for(stage_a_chunks("d1", 4))
    raw = _raw(packed_answer(job))
    status, parsed, error = classify_packed_response(raw, job)
    assert status == STATUS_EMPTY and error == ""
    assert all(v == [] for v in parsed.values())
    saved = response_from_ai_query(job, raw, None, model="m")
    assert saved.status == STATUS_EMPTY


def test_missing_passage_result_makes_the_response_unusable() -> None:
    job, _ = _job_for(stage_a_chunks("d1", 3))
    answer = packed_answer(job)
    answer["passages"].pop()  # drop the last passage
    with pytest.raises(PackedResponseError, match="missing"):
        parse_packed_response(_raw(answer), job)
    saved = response_from_ai_query(job, _raw(answer), None, model="m")
    assert saved.status == STATUS_PARSE_FAILED
    assert "d1-c2" in saved.error
    assert saved.raw_text  # kept, so the failure can be inspected


def test_unknown_chunk_id_makes_the_response_unusable() -> None:
    job, _ = _job_for(stage_a_chunks("d1", 2))
    answer = packed_answer(job)
    answer["passages"][1]["chunk_id"] = "not-in-this-pack"
    with pytest.raises(PackedResponseError, match="unknown chunk_id"):
        parse_packed_response(_raw(answer), job)


def test_duplicate_chunk_id_makes_the_response_unusable() -> None:
    job, _ = _job_for(stage_a_chunks("d1", 2))
    answer = packed_answer(job)
    answer["passages"][1]["chunk_id"] = answer["passages"][0]["chunk_id"]
    with pytest.raises(PackedResponseError, match="more than once"):
        parse_packed_response(_raw(answer), job)


def test_wrong_shape_makes_the_response_unusable() -> None:
    job, _ = _job_for(stage_a_chunks("d1", 2))
    for raw in ('{"mentions": []}', '{"passages": "x"}', '{"passages": [1]}'):
        status, parsed, error = classify_packed_response(raw, job)
        assert status == STATUS_PARSE_FAILED and parsed is None and error


def test_type_disabled_for_the_step_makes_the_response_unusable() -> None:
    # Agency is enabled at step 2 and disabled at step 3.
    job, _ = _job_for(stage_a_chunks("d1", 2, step=3))
    answer = packed_answer(job, {"d1-c0": [MINISTRY_TEXT]}, ontology_type="Agency")
    with pytest.raises(PackedResponseError, match="disabled"):
        parse_packed_response(_raw(answer), job)
    ok_job, _ = _job_for(stage_a_chunks("d1", 2, step=2))
    ok = packed_answer(ok_job, {"d1-c0": [MINISTRY_TEXT]}, ontology_type="Agency")
    assert parse_packed_response(_raw(ok), ok_job)["d1-c0"]


def test_span_repair_uses_the_text_of_the_returned_chunk_id() -> None:
    chunks = stage_a_chunks("d1", 2)
    # Passage 1 is longer, so its real offset differs from passage 0.
    chunks[1] = {**chunks[1], "chunk_text": "Début plus long de texte. " + chunks[1]["chunk_text"]}
    job, onto = _job_for(chunks)
    real = job.chunk_texts["d1-c1"].index(MINISTRY_TEXT)
    wrong = job.chunk_texts["d1-c0"].index(MINISTRY_TEXT)
    assert real != wrong
    answer = {
        "passages": [
            {"chunk_id": "d1-c0", "mentions": []},
            {
                "chunk_id": "d1-c1",
                "mentions": [
                    {
                        "surface_text": MINISTRY_TEXT,
                        "char_start": wrong,  # offset from the other passage
                        "char_end": wrong + len(MINISTRY_TEXT),
                        "ontology_type": "Ministry",
                        "confidence": 0.9,
                    }
                ],
            },
        ]
    }
    store = InMemoryResponseStore()
    store.put(response_from_ai_query(job, _raw(answer), None, model="m"))
    collected = collect_stage_a([job], store, onto, provenance_for_job=lambda j: _prov())
    (m,) = collected.mentions_by_document["d1"]
    assert m.chunk_id == "d1-c1"
    assert (m.char_start, m.char_end) == (real, real + len(MINISTRY_TEXT))
    assert job.chunk_texts["d1-c1"][m.char_start : m.char_end] == MINISTRY_TEXT
    assert collected.reject_counts.get("span_recovered") == 1


def test_surface_found_only_in_another_passage_is_dropped_not_a_failed_pack() -> None:
    chunks = stage_a_chunks("d1", 2)
    chunks[1] = {**chunks[1], "chunk_text": "Aucun acteur ici."}
    job, _ = _job_for(chunks)
    answer = {
        "passages": [
            {"chunk_id": "d1-c0", "mentions": []},
            {
                "chunk_id": "d1-c1",
                "mentions": [
                    {
                        "surface_text": MINISTRY_TEXT,
                        "char_start": 8,
                        "char_end": 8 + len(MINISTRY_TEXT),
                        "ontology_type": "Ministry",
                        "confidence": 0.9,
                    }
                ],
            },
        ]
    }
    parsed = parse_packed_response(_raw(answer), job)
    counts: dict[str, int] = {}
    accepted = validate_mentions(
        parsed["d1-c1"],
        job.chunk_texts["d1-c1"],
        _ontology(),
        reject_counts=counts,
        entity_category=job.request.entity_category,
        step_number=job.request.step_number,
    )
    assert accepted == []
    assert counts["bad_span"] == 1


def test_a_mention_cannot_claim_another_chunk_id() -> None:
    job, _ = _job_for(stage_a_chunks("d1", 2))
    answer = packed_answer(job, {"d1-c0": [MINISTRY_TEXT]})
    answer["passages"][0]["mentions"][0]["chunk_id"] = "d1-c1"
    parsed = parse_packed_response(_raw(answer), job)
    assert parsed["d1-c0"][0].chunk_id == "d1-c0"
    assert parsed["d1-c1"] == []


def test_surface_found_in_no_passage_is_dropped_as_bad_span_not_a_failed_pack() -> None:
    job, _ = _job_for(stage_a_chunks("d1", 2))
    answer = packed_answer(job, {"d1-c0": [MINISTRY_TEXT]})
    answer["passages"][0]["mentions"].append(
        {
            "surface_text": "texte qui ne figure nulle part",
            "char_start": 0,
            "char_end": 10,
            "ontology_type": "Ministry",
            "confidence": 0.9,
        }
    )
    parsed = parse_packed_response(_raw(answer), job)
    assert len(parsed["d1-c0"]) == 2
    counts: dict[str, int] = {}
    accepted = validate_mentions(
        parsed["d1-c0"],
        job.chunk_texts["d1-c0"],
        _ontology(),
        reject_counts=counts,
        entity_category=job.request.entity_category,
        step_number=job.request.step_number,
    )
    assert counts["bad_span"] == 1
    assert len(accepted) == 1
