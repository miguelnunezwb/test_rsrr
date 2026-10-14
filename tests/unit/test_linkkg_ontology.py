"""Unit tests for LINK-KG ontology modes, predicates, and deterministic ids.

Step 1 / Wave 0: source-only. Do not execute pytest as part of Step 1.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from rsrs.linkkg.ontology import (
    INITIAL_PREDICATE_ALLOWLIST,
    category_mode,
    load_ontology,
    load_predicates,
    ontology_fingerprint,
    predicate_fingerprint,
    stage_a_prompt_id,
)
from rsrs.linkkg.provenance import deterministic_id, entity_id, mention_id


REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("category", "expected_mode"),
    [
        ("1. Institutional Actor", "identity"),
        ("2. Governing Instrument", "identity"),
        ("3. Program / Project", "identity"),
        ("4. Location", "identity"),
        ("5. Facility / Asset", "identity"),
        ("6. Responsibility Concept", "controlled"),
        ("7. Information Resource / System", "hybrid"),
        ("8. Financial Resource / Mechanism", "hybrid"),
        ("9. Process / Transaction Concept", "controlled"),
        ("10. Infrastructure Attribute / Condition", "property"),
        ("11. Risk / Event / Context", "hybrid"),
        ("12. Stakeholder / Beneficiary", "excluded"),
    ],
)
def test_category_mode_assignment(category: str, expected_mode: str) -> None:
    assert category_mode(category) == expected_mode


def test_category_mode_accepts_label_without_number() -> None:
    assert category_mode("Financial Resource / Mechanism") == "hybrid"
    assert category_mode("Institutional Actor") == "identity"


def test_load_predicates_strips_designs_whitespace() -> None:
    predicates = load_predicates(REPO_ROOT)
    names = predicates.names()
    assert "designs" in names
    assert "designs " not in names
    assert predicates.get("designs") is not None
    assert predicates.get("designs ") is not None  # strip on lookup via normalize path
    # Direct get strips the query key
    assert predicates.get("designs ").relationship == "designs"


def test_excluded_categories_10_and_12() -> None:
    assert category_mode("10. Infrastructure Attribute / Condition") == "property"
    assert category_mode("12. Stakeholder / Beneficiary") == "excluded"

    with pytest.raises(ValueError, match="no Stage A entity prompt"):
        stage_a_prompt_id("10. Infrastructure Attribute / Condition")
    with pytest.raises(ValueError, match="no Stage A entity prompt"):
        stage_a_prompt_id("12. Stakeholder / Beneficiary")

    ontology = load_ontology(REPO_ROOT)
    property_rows = [
        r for r in ontology.rows if r.processing_mode == "property"
    ]
    excluded_rows = [
        r for r in ontology.rows if r.processing_mode == "excluded"
    ]
    assert property_rows
    assert excluded_rows
    assert all(r.entity_category.startswith("10.") for r in property_rows)
    assert all(r.entity_category.startswith("12.") for r in excluded_rows)


def test_deterministic_ids_stable_across_calls() -> None:
    a = deterministic_id("mention", "c1", "0", "5", "hello")
    b = deterministic_id("mention", "c1", "0", "5", "hello")
    assert a == b
    assert len(a) == 24

    mid1 = mention_id("chunk-1", 10, 20, "Ministère")
    mid2 = mention_id("chunk-1", 10, 20, "Ministère")
    assert mid1 == mid2

    eid1 = entity_id("SN", "1. Institutional Actor", "Ministère de l'Éducation")
    eid2 = entity_id("SN", "1. Institutional Actor", "Ministère de l'Éducation")
    assert eid1 == eid2
    assert eid1 != entity_id(
        "ML", "1. Institutional Actor", "Ministère de l'Éducation"
    )


def test_ontology_and_predicate_fingerprints_are_short_hex() -> None:
    ofp = ontology_fingerprint(REPO_ROOT)
    pfp = predicate_fingerprint(REPO_ROOT)
    assert len(ofp) == 16
    assert len(pfp) == 16
    assert all(c in "0123456789abcdef" for c in ofp)
    assert all(c in "0123456789abcdef" for c in pfp)


def test_initial_predicate_allowlist_subset_of_ontology() -> None:
    names = load_predicates(REPO_ROOT).names()
    missing = INITIAL_PREDICATE_ALLOWLIST - names
    assert not missing, f"allowlist predicates missing from ontology: {missing}"


def test_excluded_predicates_not_in_allowlist() -> None:
    from rsrs.linkkg.ontology import EXCLUDED_PREDICATES_FIRST_PASS

    overlap = INITIAL_PREDICATE_ALLOWLIST & EXCLUDED_PREDICATES_FIRST_PASS
    assert not overlap, f"excluded predicates still in allowlist: {overlap}"


def test_allowlist_plus_excluded_covers_ontology_predicates() -> None:
    from rsrs.linkkg.ontology import EXCLUDED_PREDICATES_FIRST_PASS

    names = load_predicates(REPO_ROOT).names()
    covered = INITIAL_PREDICATE_ALLOWLIST | EXCLUDED_PREDICATES_FIRST_PASS
    # located_in appears twice in the CSV; names() is a unique set.
    assert names <= covered, (
        f"ontology predicates neither allowed nor excluded: {names - covered}"
    )


def test_allowlist_predicates_have_direction_metadata() -> None:
    from rsrs.linkkg.ontology import PREDICATE_DIRECTION

    missing = INITIAL_PREDICATE_ALLOWLIST - PREDICATE_DIRECTION.keys()
    assert not missing, f"allowlist predicates missing PREDICATE_DIRECTION: {missing}"


def test_stage_a_prompt_mapping_for_identity_and_concepts() -> None:
    assert stage_a_prompt_id("1. Institutional Actor") == "linkkg.stage_a.actors"
    assert stage_a_prompt_id("6. Responsibility Concept") == "linkkg.stage_a.concepts"
    assert stage_a_prompt_id("9. Process / Transaction Concept") == (
        "linkkg.stage_a.concepts"
    )
    assert stage_a_prompt_id("11. Risk / Event / Context") == "linkkg.stage_a.risk"
