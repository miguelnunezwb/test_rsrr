"""Unit tests for LINK-KG Stage 2 pipeline parse and gold base projection."""

from __future__ import annotations

import json
from pathlib import Path

from rsrs.linkkg.ontology import (
    INITIAL_PREDICATE_ALLOWLIST,
    STAGE_A_PROMPT_BY_CATEGORY_NUMBER,
    STAGE_B_PROMPT_BY_CATEGORY_NUMBER,
    load_ontology,
    stage_b_prompt_id,
)
from pyspark.sql.types import (
    ArrayType,
    BooleanType,
    DoubleType,
    IntegerType,
    StringType,
    TimestampType,
)

import pytest

from rsrs.linkkg.pipeline import (
    ALL_SUPPORTED_CATEGORY_NUMBERS,
    PILOT_CATEGORY_NUMBERS,
    PILOT_DOCUMENT_ID,
    PILOT_PREDICATE_ALLOWLIST,
    build_graph_entity_context,
    category_numbers_for_preset,
    check_category_agreement,
    enabled_categories,
    gold_entity_base_row,
    gold_relationship_base_row,
    mapping_to_row,
    mappings_write_schema,
    mention_to_row,
    mentions_write_schema,
    parse_mentions_payload,
    parse_mappings_payload,
    parse_replacements_payload,
    parse_triples_payload,
    prompt_ids_for_category_numbers,
    resolved_to_row,
    resolved_write_schema,
    pending_document_ids,
    rows_by_document,
    select_target_document_ids,
)
from rsrs.linkkg.provenance import build_provenance
from rsrs.linkkg.records import CanonicalEntity, Mention
from rsrs.linkkg.stage_c import build_resolved_chunk

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "linkkg" / "fake_caller"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_parse_mentions_from_fixture() -> None:
    payload = _load("stage_a_actors.json")
    mentions = parse_mentions_payload(payload)
    assert len(mentions) == 3
    assert mentions[0].surface_text == "MEN"
    assert mentions[0].chunk_id == "chunk-fr-inst-001"
    row = mention_to_row(mentions[0])
    assert row["mention_id"] == mentions[0].mention_id
    assert row["document_id"] == "doc-fr-decree-001"
    assert "created_at" in row


def test_parse_mentions_from_json_string() -> None:
    payload = _load("stage_a_actors.json")
    mentions = parse_mentions_payload(json.dumps(payload))
    assert len(mentions) == 3


def test_parse_mentions_coerces_list_offsets() -> None:
    payload = {
        "mentions": [
            {
                "surface_text": "MEN",
                "chunk_id": "chunk-1",
                "document_id": "doc-1",
                "country": "ML",
                "char_start": [12, 15],
                "char_end": ["20"],
                "entity_category": "1. Institutional Actor",
                "confidence": [0.9],
            }
        ]
    }
    mentions = parse_mentions_payload(payload)
    assert len(mentions) == 1
    assert mentions[0].char_start == 12
    assert mentions[0].char_end == 20
    assert mentions[0].confidence == 0.9


def test_parse_mentions_defaults_unusable_offsets() -> None:
    payload = {
        "mentions": [
            {
                "surface_text": "MEN",
                "char_start": {"from": 3},
                "char_end": None,
                "confidence": "n/a",
            }
        ]
    }
    mentions = parse_mentions_payload(payload)
    assert len(mentions) == 1
    assert mentions[0].char_start == 0
    assert mentions[0].char_end == 0
    assert mentions[0].confidence == 0.0


def test_parse_mappings_and_entities() -> None:
    payload = _load("stage_b_map.json")
    mappings, entities = parse_mappings_payload(payload)
    assert len(mappings) == 4
    assert any(m.status == "unresolved" for m in mappings)
    assert len(entities) == 2
    row = mapping_to_row(
        mappings[0],
        chunk_id="chunk-fr-inst-001",
        document_id="doc-fr-decree-001",
        entity_category="1. Institutional Actor",
    )
    assert row["status"] == "mapped"
    assert row["canonical_entity_id"]


def test_parse_replacements_and_resolved_row() -> None:
    payload = _load("stage_c_ledger.json")
    replacements, unresolved = parse_replacements_payload(payload)
    assert len(replacements) == 2
    assert unresolved == ["5a53857d6fd4df97a28e7442"]

    chunk_text = (
        "Le MEN assure la planification des infrastructures scolaires. "
        "La Direction des Infrastructures scolaires et l'Office régional Zeta "
        "appliquent le décret en vigueur."
    )
    # Use only the MEN replacement with a matching mapping for fidelity.
    b_payload = _load("stage_b_map.json")
    mappings, _ = parse_mappings_payload(b_payload)
    ledger = [replacements[0]]
    resolved = build_resolved_chunk(
        chunk_id="chunk-fr-inst-001",
        original_text=chunk_text,
        ledger=ledger,
        mappings=mappings,
        provenance=build_provenance(prompt_id="linkkg.stage_c.resolve"),
        unresolved_mention_ids=tuple(unresolved),
        resolved_version="v1",
    )
    row = resolved_to_row(resolved, document_id="doc-fr-decree-001")
    assert row["chunk_id"] == "chunk-fr-inst-001"
    assert "Ministère" in row["resolved_text"] or row["fidelity_ok"] is False
    assert "ledger_json" in row


def test_parse_triples_and_gold_base_projection() -> None:
    payload = _load("graph_triples.json")
    triples = parse_triples_payload(payload)
    assert len(triples) == 2
    assert triples[0].predicate == "responsible_for"

    b_payload = _load("stage_b_map.json")
    _, entities = parse_mappings_payload(b_payload)
    ge = gold_entity_base_row(entities[0])
    assert set(ge) >= {
        "entity_id",
        "canonical_name",
        "entity_type",
        "aliases",
        "source_chunk_ids",
        "created_at",
        "updated_at",
    }
    assert "schema_category" not in ge

    gr = gold_relationship_base_row(triples[0])
    assert set(gr) >= {
        "relationship_id",
        "subject_entity_id",
        "predicate",
        "object_entity_id",
        "source_chunk_id",
        "document_id",
        "created_at",
    }
    assert "excerpt" not in gr


def test_build_graph_entity_context_includes_controlled_with_mapped() -> None:
    """Controlled concepts must stay in the extract prompt even when mapped ids exist."""
    p = build_provenance()
    ents = {
        "a": CanonicalEntity(
            entity_id="a",
            canonical_name="Actor",
            entity_category="1. Institutional Actor",
            entity_sub_category="Institution or public body",
            processing_mode="identity",
            node_origin="extracted_instance",
            aliases=(),
            description="",
            status="provisional",
            source_mention_ids=(),
            source_chunk_ids=(),
            memory_version="v",
            provenance=p,
        ),
        "c": CanonicalEntity(
            entity_id="c",
            canonical_name="Planning",
            entity_category="6. Responsibility Concept",
            entity_sub_category="Lifecycle delivery",
            processing_mode="controlled",
            node_origin="controlled_ontology",
            aliases=(),
            description="",
            status="confirmed",
            source_mention_ids=(),
            source_chunk_ids=(),
            memory_version="v",
            provenance=p,
        ),
    }
    ctx = build_graph_entity_context(ents, mapped_ids=["a"], include_controlled=True)
    assert {e["entity_id"] for e in ctx} == {"a", "c"}


def test_pilot_constants_and_category_prompt_ids() -> None:
    assert PILOT_DOCUMENT_ID == "db59dcab21e655194e1e70a70edca707"
    assert PILOT_CATEGORY_NUMBERS == (
        "1",
        "2",
        "3",
        "6",
    )
    assert "4" not in PILOT_CATEGORY_NUMBERS
    assert "5" not in PILOT_CATEGORY_NUMBERS
    assert "10" not in PILOT_CATEGORY_NUMBERS
    assert "12" not in PILOT_CATEGORY_NUMBERS
    assert PILOT_PREDICATE_ALLOWLIST == INITIAL_PREDICATE_ALLOWLIST
    assert "governs" in PILOT_PREDICATE_ALLOWLIST
    assert "responsible_for" in PILOT_PREDICATE_ALLOWLIST

    a_ids = prompt_ids_for_category_numbers(PILOT_CATEGORY_NUMBERS, stage="a")
    b_ids = prompt_ids_for_category_numbers(PILOT_CATEGORY_NUMBERS, stage="b")
    assert "linkkg.stage_a.actors" in a_ids
    assert "linkkg.stage_a.instruments" in a_ids
    assert "linkkg.stage_a.concepts" in a_ids
    assert "linkkg.stage_b.instruments" in b_ids
    assert STAGE_B_PROMPT_BY_CATEGORY_NUMBER["1"] == "linkkg.stage_b.actors"

    ontology = load_ontology(REPO_ROOT)
    cats = enabled_categories(ontology, PILOT_CATEGORY_NUMBERS)
    assert any(c.startswith("1.") for c in cats)
    assert any(c.startswith("2.") for c in cats)
    assert any(c.startswith("6.") for c in cats)
    assert not any(c.startswith("10.") for c in cats)
    assert not any(c.startswith("12.") for c in cats)
    assert stage_b_prompt_id(cats[0])


def test_all_supported_preset_covers_every_category_with_prompts() -> None:
    assert category_numbers_for_preset("all_supported") == ALL_SUPPORTED_CATEGORY_NUMBERS
    assert ALL_SUPPORTED_CATEGORY_NUMBERS == (
        "1", "2", "3", "4", "5", "6", "7", "8", "9", "11"
    )
    assert "10" not in ALL_SUPPORTED_CATEGORY_NUMBERS
    assert "12" not in ALL_SUPPORTED_CATEGORY_NUMBERS
    for stage in ("a", "b"):
        prompt_ids = prompt_ids_for_category_numbers(
            ALL_SUPPORTED_CATEGORY_NUMBERS, stage=stage
        )
        assert prompt_ids
        for number in ALL_SUPPORTED_CATEGORY_NUMBERS:
            table = (
                STAGE_A_PROMPT_BY_CATEGORY_NUMBER
                if stage == "a"
                else STAGE_B_PROMPT_BY_CATEGORY_NUMBER
            )
            assert number in table
    ontology = load_ontology(REPO_ROOT)
    cats = enabled_categories(ontology, ALL_SUPPORTED_CATEGORY_NUMBERS)
    numbers = {c.split(".")[0] for c in cats}
    assert numbers == set(ALL_SUPPORTED_CATEGORY_NUMBERS)


def test_check_category_agreement_warns_on_partial_and_raises_on_empty(capsys) -> None:
    chosen = check_category_agreement(["1", "2", "3"], ["1", "3"], stage="06b")
    assert chosen == ("1", "2", "3")
    out = capsys.readouterr().out
    assert "WARNING 06b" in out
    assert "['2']" in out
    assert check_category_agreement(["1"], ["1", "2"], stage="06b") == ("1",)
    assert "WARNING" not in capsys.readouterr().out
    with pytest.raises(ValueError, match="no categories"):
        check_category_agreement(["1"], [], stage="06c")


def test_select_target_document_ids_empty_filters_keep_chunked_ids() -> None:
    ids = select_target_document_ids(
        ["b", "a", "b", ""],
        document_id_filter=[],
        country_by_document={"a": "ML", "b": "BF"},
        country_filter="",
    )
    assert ids == ["a", "b"]


def test_select_target_document_ids_applies_country_and_document_filters() -> None:
    ids = select_target_document_ids(
        ["a", "b", "c"],
        document_id_filter=["b", "c", "missing"],
        country_by_document={"a": "ML", "b": "BF", "c": "BF"},
        country_filter="BF",
    )
    assert ids == ["b", "c"]


def test_pending_document_ids_skips_finished_documents() -> None:
    pending = pending_document_ids(["a", "b", "c", "b"], ["b", "", "d"])
    assert pending == ["a", "c"]


def test_rows_by_document_keeps_an_empty_list_for_each_id() -> None:
    grouped = rows_by_document(
        [{"document_id": "a", "n": 1}, {"document_id": "a", "n": 2}],
        ["a", "b"],
    )
    assert [row["n"] for row in grouped["a"]] == [1, 2]
    assert grouped["b"] == []


def test_mentions_write_schema_covers_null_optional_fields() -> None:
    """Optional None fields must still have typed Spark columns (no NullType)."""
    mention = Mention(
        mention_id="m1",
        chunk_id="c1",
        document_id=PILOT_DOCUMENT_ID,
        country="ML",
        surface_text="suivre",
        char_start=0,
        char_end=6,
        entity_category="6. Concept / Theme",
        entity_sub_category="",
        processing_mode="concept",
        mention_kind="concept",
        description="",
        administrative_level=None,
        confidence=0.5,
        reason_code="",
        candidate_concept_id=None,
        provenance=build_provenance(prompt_id="linkkg.stage_a.concepts"),
    )
    row = mention_to_row(mention)
    assert row["administrative_level"] is None
    assert row["candidate_concept_id"] is None

    schema = mentions_write_schema()
    by_name = {f.name: f for f in schema.fields}
    assert set(by_name) == set(row)
    assert isinstance(by_name["administrative_level"].dataType, StringType)
    assert isinstance(by_name["candidate_concept_id"].dataType, StringType)
    assert isinstance(by_name["char_start"].dataType, IntegerType)
    assert isinstance(by_name["confidence"].dataType, DoubleType)
    assert isinstance(by_name["created_at"].dataType, TimestampType)
    assert by_name["administrative_level"].nullable is True
    assert by_name["candidate_concept_id"].nullable is True


def test_mappings_and_resolved_write_schemas_type_nullables() -> None:
    map_schema = mappings_write_schema()
    map_fields = {f.name: f for f in map_schema.fields}
    assert isinstance(map_fields["canonical_entity_id"].dataType, StringType)
    assert map_fields["canonical_entity_id"].nullable is True
    assert isinstance(map_fields["confidence"].dataType, DoubleType)

    res_schema = resolved_write_schema()
    res_fields = {f.name: f for f in res_schema.fields}
    assert isinstance(res_fields["rejection_reason"].dataType, StringType)
    assert res_fields["rejection_reason"].nullable is True
    assert isinstance(res_fields["unresolved_mention_ids"].dataType, ArrayType)
    assert isinstance(res_fields["fidelity_ok"].dataType, BooleanType)
