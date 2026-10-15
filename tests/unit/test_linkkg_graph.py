"""Unit tests for LINK-KG graph seeding, predicates, validation, and gold projection.

Step 1 / Wave 0–1: source-only. Do not execute pytest as part of Step 1.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from rsrs.linkkg.graph import (
    dedupe_triples,
    normalize_predicate,
    project_gold_entity,
    project_gold_relationship,
    property_assertion_from_observation,
    seed_controlled_concepts,
    validate_triple,
)
from rsrs.linkkg.ontology import (
    INITIAL_PREDICATE_ALLOWLIST,
    PREDICATE_DIRECTION,
    category_mode,
    load_ontology,
    load_predicates,
)
from rsrs.linkkg.provenance import build_provenance, concept_entity_id
from rsrs.linkkg.records import CanonicalEntity, RelationshipTriple


REPO_ROOT = Path(__file__).resolve().parents[2]


def _prov(**kwargs):
    defaults = dict(
        prompt_id="linkkg.graph.extract",
        prompt_fingerprint="pfp",
        project_context_fingerprint="pcfp",
        locale_fingerprint="lfp",
        model="test-model",
        reasoning_effort="low",
        ontology_fingerprint="ofp",
        predicate_fingerprint="prfp",
        input_table_version="v0",
    )
    defaults.update(kwargs)
    return build_provenance(**defaults)


def _entity(
    *,
    entity_id: str,
    canonical_name: str,
    entity_category: str,
    node_origin: str = "extracted_instance",
    **kwargs,
) -> CanonicalEntity:
    extras = {
        "entity_sub_category": "",
        "processing_mode": category_mode(entity_category),
        "aliases": (),
        "description": "",
        "status": "confirmed",
        "source_mention_ids": (),
        "source_chunk_ids": ("chunk-1",),
        "memory_version": "m1",
        "provenance": _prov(),
        "country": "XX",
        "administrative_level": None,
    }
    extras.update(kwargs)
    return CanonicalEntity(
        entity_id=entity_id,
        canonical_name=canonical_name,
        entity_category=entity_category,
        node_origin=node_origin,  # type: ignore[arg-type]
        **extras,
    )


def _triple(
    *,
    subject: str,
    predicate: str,
    object_: str,
    relationship_id: str = "rel-1",
    source_chunk_id: str = "chunk-1",
    document_id: str = "doc-1",
    excerpt: str = "evidence text",
    confidence: float = 0.9,
    status: str = "accepted",
) -> RelationshipTriple:
    return RelationshipTriple(
        relationship_id=relationship_id,
        subject_entity_id=subject,
        predicate=predicate,
        object_entity_id=object_,
        source_chunk_id=source_chunk_id,
        document_id=document_id,
        excerpt=excerpt,
        confidence=confidence,
        status=status,
        provenance=_prov(),
    )


def test_seed_controlled_concepts_excludes_categories_10_and_12() -> None:
    ontology = load_ontology(REPO_ROOT)
    seeded = seed_controlled_concepts(ontology, provenance=_prov())

    assert seeded
    assert all(e.node_origin == "controlled_ontology" for e in seeded)
    assert all(
        category_mode(e.entity_category) in ("controlled", "hybrid") for e in seeded
    )
    assert not any(e.entity_category.startswith("10.") for e in seeded)
    assert not any(e.entity_category.startswith("12.") for e in seeded)

    numbers = {e.entity_category.split(".", 1)[0] for e in seeded}
    assert numbers <= {"6", "7", "8", "9", "11"}
    assert "6" in numbers
    assert "9" in numbers

    limited = seed_controlled_concepts(
        ontology, provenance=_prov(), category_numbers=("1", "2", "3", "6")
    )
    limited_numbers = {e.entity_category.split(".", 1)[0] for e in limited}
    assert limited_numbers == {"6"}

    # Deterministic concept ids match provenance helper.
    sample = seeded[0]
    assert sample.entity_id == concept_entity_id(
        sample.entity_category, sample.canonical_name
    )


def test_normalize_predicate_strips_designs_whitespace() -> None:
    predicates = load_predicates(REPO_ROOT)
    assert normalize_predicate("designs ", predicates) == "designs"
    assert normalize_predicate("  designs  ", predicates) == "designs"
    assert normalize_predicate("designs", predicates) == "designs"
    assert normalize_predicate("not_a_real_predicate", predicates) is None
    assert normalize_predicate("", predicates) is None


def test_validate_triple_rejects_missing_endpoint_bad_predicate_and_cat_12() -> None:
    predicates = load_predicates(REPO_ROOT)
    actor = _entity(
        entity_id="e-actor",
        canonical_name="Ministry",
        entity_category="1. Institutional Actor",
    )
    concept = _entity(
        entity_id="e-plan",
        canonical_name="Planning",
        entity_category="6. Responsibility Concept",
        node_origin="controlled_ontology",
        country=None,
        source_chunk_ids=(),
    )
    beneficiary = _entity(
        entity_id="e-ben",
        canonical_name="Students",
        entity_category="12. Stakeholder / Beneficiary",
    )
    entities = {
        actor.entity_id: actor,
        concept.entity_id: concept,
        beneficiary.entity_id: beneficiary,
    }

    ok, reason = validate_triple(
        _triple(subject=actor.entity_id, predicate="responsible_for", object_=concept.entity_id),
        entities=entities,
        predicates=predicates,
    )
    assert ok is True
    assert reason is None

    ok, reason = validate_triple(
        _triple(subject="missing", predicate="responsible_for", object_=concept.entity_id),
        entities=entities,
        predicates=predicates,
    )
    assert ok is False
    assert reason is not None
    assert "unknown subject" in reason

    ok, reason = validate_triple(
        _triple(subject=actor.entity_id, predicate="invented_edge", object_=concept.entity_id),
        entities=entities,
        predicates=predicates,
    )
    assert ok is False
    assert reason is not None
    assert "unknown predicate" in reason

    ok, reason = validate_triple(
        _triple(subject=actor.entity_id, predicate="serves", object_=concept.entity_id),
        entities=entities,
        predicates=predicates,
        allowlist=INITIAL_PREDICATE_ALLOWLIST,
    )
    assert ok is False
    assert reason is not None
    assert "allowlist" in reason

    ok, reason = validate_triple(
        _triple(
            subject=actor.entity_id,
            predicate="supports",
            object_=beneficiary.entity_id,
        ),
        entities=entities,
        predicates=predicates,
    )
    assert ok is False
    assert reason is not None
    assert "excluded" in reason

    ok, reason = validate_triple(
        _triple(
            subject=actor.entity_id,
            predicate="responsible_for",
            object_=actor.entity_id,
        ),
        entities=entities,
        predicates=predicates,
    )
    assert ok is False
    assert reason is not None
    assert "self-edge" in reason

    # Direction metadata is present for allowlisted predicates.
    assert "responsible_for" in PREDICATE_DIRECTION
    ok, reason = validate_triple(
        _triple(subject=actor.entity_id, predicate="responsible_for", object_=concept.entity_id),
        entities=entities,
        predicates=predicates,
        require_direction=True,
    )
    assert ok is True


def test_validate_triple_accepts_category_without_number() -> None:
    predicates = load_predicates(REPO_ROOT)
    actor = _entity(
        entity_id="e-actor",
        canonical_name="Ministry",
        entity_category="1. Institutional Actor",
    )
    finance = _entity(
        entity_id="e-fund",
        canonical_name="Budget",
        entity_category="Financial Resource / Mechanism",
    )
    entities = {actor.entity_id: actor, finance.entity_id: finance}
    ok, reason = validate_triple(
        _triple(
            subject=actor.entity_id,
            predicate="allocates_budget_to",
            object_=finance.entity_id,
        ),
        entities=entities,
        predicates=predicates,
    )
    assert ok is True
    assert reason is None


def test_validate_triple_rejects_unknown_category() -> None:
    predicates = load_predicates(REPO_ROOT)
    actor = _entity(
        entity_id="e-actor",
        canonical_name="Ministry",
        entity_category="1. Institutional Actor",
    )
    mystery = CanonicalEntity(
        entity_id="e-mystery",
        canonical_name="Unknown",
        entity_category="Not A Real Category",
        entity_sub_category="",
        processing_mode="identity",
        aliases=(),
        description="",
        status="confirmed",
        source_mention_ids=(),
        source_chunk_ids=("chunk-1",),
        memory_version="m1",
        provenance=_prov(),
        country="XX",
        administrative_level=None,
        node_origin="extracted_instance",
    )
    entities = {actor.entity_id: actor, mystery.entity_id: mystery}
    ok, reason = validate_triple(
        _triple(
            subject=actor.entity_id,
            predicate="supports",
            object_=mystery.entity_id,
        ),
        entities=entities,
        predicates=predicates,
    )
    assert ok is False
    assert reason is not None
    assert "Unknown ontology category" in reason


def test_property_assertion_from_observation_category_10() -> None:
    assertion = property_assertion_from_observation(
        property_label="Condition",
        property_value="damaged",
        source_chunk_id="chunk-1",
        document_id="doc-1",
        excerpt="the building is damaged",
        provenance=_prov(),
        subject_entity_id="e-facility",
        entity_category="10. Infrastructure Attribute / Condition",
    )
    assert assertion.assertion_id
    assert assertion.property_label == "Condition"
    assert assertion.subject_entity_id == "e-facility"

    with pytest.raises(ValueError, match="category 10"):
        property_assertion_from_observation(
            property_label="Students",
            property_value="",
            source_chunk_id="chunk-1",
            document_id="doc-1",
            excerpt="x",
            provenance=_prov(),
            entity_category="12. Stakeholder / Beneficiary",
        )


def test_dedupe_triples_keeps_distinct_evidence() -> None:
    a = _triple(
        subject="s1",
        predicate="part_of",
        object_="o1",
        relationship_id="r1",
        source_chunk_id="c1",
        excerpt="first",
    )
    dup = _triple(
        subject="s1",
        predicate="part_of",
        object_="o1",
        relationship_id="r1-dup",
        source_chunk_id="c1",
        excerpt="first",
    )
    other_evidence = _triple(
        subject="s1",
        predicate="part_of",
        object_="o1",
        relationship_id="r2",
        source_chunk_id="c2",
        excerpt="second",
    )
    result = dedupe_triples([a, dup, other_evidence])
    assert len(result) == 2
    excerpts = {t.excerpt for t in result}
    assert excerpts == {"first", "second"}


def test_project_gold_entity_and_relationship_have_current_and_extended_keys() -> None:
    entity = _entity(
        entity_id="e1",
        canonical_name="Ministry of Education",
        entity_category="1. Institutional Actor",
        entity_sub_category="Institution or public body",
        aliases=("MoE",),
        country="SN",
        status="confirmed",
    )
    projected = project_gold_entity(entity)
    for key in (
        "entity_id",
        "canonical_name",
        "entity_type",
        "aliases",
        "source_chunk_ids",
    ):
        assert key in projected
    for key in (
        "schema_category",
        "subcategory",
        "node_origin",
        "country",
        "status",
        "memory_version",
        "ontology_fingerprint",
        "prompt_id",
        "prompt_fingerprint",
        "model",
    ):
        assert key in projected
    assert projected["entity_type"] == entity.entity_category
    assert projected["schema_category"] == entity.entity_category
    assert projected["aliases"] == ["MoE"]

    triple = _triple(
        subject="e1",
        predicate="responsible_for",
        object_="e2",
    )
    rel = project_gold_relationship(triple)
    for key in (
        "relationship_id",
        "subject_entity_id",
        "predicate",
        "object_entity_id",
        "source_chunk_id",
        "document_id",
    ):
        assert key in rel
    for key in (
        "excerpt",
        "confidence",
        "status",
        "ontology_fingerprint",
        "predicate_fingerprint",
        "prompt_id",
        "prompt_fingerprint",
        "model",
    ):
        assert key in rel
    assert rel["predicate"] == "responsible_for"
    assert rel["confidence"] == 0.9
