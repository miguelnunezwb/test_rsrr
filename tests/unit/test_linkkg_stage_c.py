"""Unit tests for LINK-KG Stage C ledger application and fidelity gate.

Step 1: source-only. Do not execute pytest as part of Step 1.
"""

from __future__ import annotations

import pytest

from rsrs.linkkg.provenance import build_provenance
from rsrs.linkkg.records import MentionMapping, Replacement
from rsrs.linkkg.stage_c import (
    apply_replacement_ledger,
    build_resolved_chunk,
    check_fidelity,
)


def _prov(**kwargs):
    return build_provenance(
        prompt_id=kwargs.get("prompt_id", "linkkg.stage_c.resolve"),
        prompt_fingerprint=kwargs.get("prompt_fingerprint", "fp"),
        model=kwargs.get("model", "test-model"),
        reasoning_effort=kwargs.get("reasoning_effort", "low"),
        ontology_fingerprint=kwargs.get("ontology_fingerprint", "ont"),
        predicate_fingerprint=kwargs.get("predicate_fingerprint", "pred"),
        input_table_version=kwargs.get("input_table_version", "v0"),
        memory_version=kwargs.get("memory_version", "mem1"),
    )


def _mapped(mention_id: str, entity_id: str) -> MentionMapping:
    return MentionMapping(
        mention_id=mention_id,
        status="mapped",
        confidence=0.9,
        evidence_basis="test",
        memory_version="mem1",
        provenance=_prov(),
        canonical_entity_id=entity_id,
    )


def _rep(
    start: int,
    end: int,
    surface: str,
    entity_id: str,
    canonical_name: str,
    replacement: str,
) -> Replacement:
    return Replacement(
        original_start=start,
        original_end=end,
        original_surface=surface,
        canonical_entity_id=entity_id,
        canonical_name=canonical_name,
        replacement_text=replacement,
    )


def test_apply_replacement_ledger_single_success() -> None:
    original = "Le MEN assure la planification."
    #                   012345678901234567890123456789
    ledger = [
        _rep(
            3,
            6,
            "MEN",
            "ent_men",
            "Ministère de l'Éducation Nationale",
            "Ministère de l'Éducation Nationale",
        )
    ]
    resolved = apply_replacement_ledger(original, ledger)
    assert resolved == (
        "Le Ministère de l'Éducation Nationale assure la planification."
    )


def test_apply_replacement_ledger_multiple_end_to_start() -> None:
    """Multiple non-overlapping spans; end→start keeps earlier offsets valid."""
    original = "AAA et BBB signent."
    #           012345678901234567
    ledger = [
        _rep(0, 3, "AAA", "ent_a", "Alpha Officiel", "Alpha Officiel"),
        _rep(7, 10, "BBB", "ent_b", "Beta Officiel", "Beta Officiel"),
    ]
    resolved = apply_replacement_ledger(original, ledger)
    assert resolved == "Alpha Officiel et Beta Officiel signent."


def test_apply_replacement_ledger_rejects_overlap() -> None:
    original = "Ministère de l'Éducation"
    ledger = [
        _rep(0, 9, "Ministère", "ent_a", "A", "A"),
        _rep(5, 14, "tère de l", "ent_b", "B", "B"),
    ]
    with pytest.raises(ValueError, match="Overlapping replacements"):
        apply_replacement_ledger(original, ledger)


def test_check_fidelity_single_replacement_ok() -> None:
    original = "Le MEN assure la planification."
    ledger = [
        _rep(
            3,
            6,
            "MEN",
            "ent_men",
            "Ministère de l'Éducation Nationale",
            "Ministère de l'Éducation Nationale",
        )
    ]
    resolved = apply_replacement_ledger(original, ledger)
    mappings = [_mapped("m1", "ent_men")]
    ok, reason = check_fidelity(original, resolved, ledger, mappings)
    assert ok is True
    assert reason is None


def test_check_fidelity_multiple_replacements_ok() -> None:
    original = "AAA et BBB signent."
    ledger = [
        _rep(0, 3, "AAA", "ent_a", "Alpha Officiel", "Alpha Officiel"),
        _rep(7, 10, "BBB", "ent_b", "Beta Officiel", "Beta Officiel"),
    ]
    resolved = apply_replacement_ledger(original, ledger)
    mappings = [_mapped("m1", "ent_a"), _mapped("m2", "ent_b")]
    ok, reason = check_fidelity(original, resolved, ledger, mappings)
    assert ok is True
    assert reason is None


def test_check_fidelity_fails_paraphrase_outside_spans() -> None:
    """Model-like rewrite outside approved spans must fail closed."""
    original = "Le MEN assure la planification selon l'article 12."
    ledger = [
        _rep(
            3,
            6,
            "MEN",
            "ent_men",
            "Ministère de l'Éducation Nationale",
            "Ministère de l'Éducation Nationale",
        )
    ]
    # Ledger-correct resolution, then a paraphrase outside the span.
    resolved = (
        "Le Ministère de l'Éducation Nationale assure la planification "
        "under article 12."
    )
    mappings = [_mapped("m1", "ent_men")]
    ok, reason = check_fidelity(original, resolved, ledger, mappings)
    assert ok is False
    assert reason is not None
    assert "does not match ledger application" in reason


def test_check_fidelity_fails_missing_mapping() -> None:
    original = "Le MEN assure la planification."
    ledger = [
        _rep(
            3,
            6,
            "MEN",
            "ent_men",
            "Ministère de l'Éducation Nationale",
            "Ministère de l'Éducation Nationale",
        )
    ]
    resolved = apply_replacement_ledger(original, ledger)
    # Mapping present but not mapped / wrong entity.
    mappings = [
        MentionMapping(
            mention_id="m1",
            status="unresolved",
            confidence=0.2,
            evidence_basis="test",
            memory_version="mem1",
            provenance=_prov(),
            canonical_entity_id=None,
        )
    ]
    ok, reason = check_fidelity(original, resolved, ledger, mappings)
    assert ok is False
    assert reason is not None
    assert "lacks mapped Stage B entity" in reason


def test_check_fidelity_plural_concept_preserves_surface() -> None:
    """Ledger may record a concept id while replacement_text keeps the surface."""
    original = "Les ministères assurent la planification."
    # Concept / plural pattern: id in ledger, wording unchanged.
    surface = "planification"
    start = original.index(surface)
    end = start + len(surface)
    ledger = [
        _rep(
            start,
            end,
            surface,
            "concept_planning",
            "Planning",
            surface,  # preserve source wording
        )
    ]
    resolved = apply_replacement_ledger(original, ledger)
    assert resolved == original
    mappings = [_mapped("m_concept", "concept_planning")]
    ok, reason = check_fidelity(original, resolved, ledger, mappings)
    assert ok is True
    assert reason is None


def test_check_fidelity_fails_translated_concept_phrase() -> None:
    original = "Les ministères assurent la planification."
    surface = "planification"
    start = original.index(surface)
    end = start + len(surface)
    ledger = [
        _rep(
            start,
            end,
            surface,
            "concept_planning",
            "Planning",
            "Planning",  # translated schema gloss — not allowed
        )
    ]
    resolved = apply_replacement_ledger(original, ledger)
    mappings = [_mapped("m_concept", "concept_planning")]
    ok, reason = check_fidelity(original, resolved, ledger, mappings)
    assert ok is False
    assert reason is not None
    assert "concept phrase translated" in reason


def test_build_resolved_chunk_fidelity_ok() -> None:
    original = "Le MEN agit."
    ledger = [
        _rep(
            3,
            6,
            "MEN",
            "ent_men",
            "Ministère de l'Éducation Nationale",
            "Ministère de l'Éducation Nationale",
        )
    ]
    chunk = build_resolved_chunk(
        chunk_id="c1",
        original_text=original,
        ledger=ledger,
        mappings=[_mapped("m1", "ent_men")],
        unresolved_mention_ids=[],
        provenance=_prov(),
        resolved_version="r1",
    )
    assert chunk.fidelity_ok is True
    assert chunk.rejection_reason is None
    assert "Ministère de l'Éducation Nationale" in chunk.resolved_text


def test_build_resolved_chunk_falls_back_on_failure() -> None:
    original = "Le MEN agit."
    ledger = [
        _rep(
            3,
            6,
            "MEN",
            "ent_men",
            "Ministère de l'Éducation Nationale",
            "Ministère de l'Éducation Nationale",
        )
    ]
    chunk = build_resolved_chunk(
        chunk_id="c1",
        original_text=original,
        ledger=ledger,
        mappings=[],  # missing mapping
        unresolved_mention_ids=("m_other",),
        provenance=_prov(),
        resolved_version="r1",
        resolved_text="Le Ministère de l'Éducation Nationale agit.",
    )
    assert chunk.fidelity_ok is False
    assert chunk.resolved_text == original
    assert chunk.rejection_reason is not None
