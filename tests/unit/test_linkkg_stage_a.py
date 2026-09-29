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
    assert payload["processing_mode"] == "identity"
    assert payload["chunk_text"] == chunk["chunk_text"]
    assert payload["chunk_char_start"] == 100
    assert payload["chunk_order"] == 3
    assert payload["administrative_levels"] == ["National", "Regional"]
    assert payload["source_language"] == "fr"
    assert payload["locale_component"] == "fr_rsrs"
    assert payload["project_name"] == "demo"
    assert payload["ontology_fingerprint"] == "test-ontology-fp"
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
