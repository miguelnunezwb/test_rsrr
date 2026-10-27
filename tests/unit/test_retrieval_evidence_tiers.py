"""Unit tests for evidence-tier size and empty-tier gates."""

from __future__ import annotations

from rsrs.retrieval.evidence_tiers import (
    empty_tier_is_error,
    estimate_tier_chars,
    missing_inventory_source_types,
    should_fetch_tier_exhaustive,
)


def test_small_corpus_uses_sql_even_when_estimate_exceeds_share() -> None:
    estimated = estimate_tier_chars(39, 3000)
    assert estimated > 84_000
    assert should_fetch_tier_exhaustive(
        corpus_chunks=39,
        estimated_chars=estimated,
        char_share=84_000,
    ) is True


def test_large_corpus_uses_ann_when_estimate_exceeds_share() -> None:
    estimated = estimate_tier_chars(167, 2600)
    assert should_fetch_tier_exhaustive(
        corpus_chunks=167,
        estimated_chars=estimated,
        char_share=56_000,
    ) is False


def test_large_corpus_uses_sql_when_estimate_fits_share() -> None:
    estimated = estimate_tier_chars(80, 500)
    assert should_fetch_tier_exhaustive(
        corpus_chunks=80,
        estimated_chars=estimated,
        char_share=50_000,
    ) is True


def test_empty_corpus_is_not_exhaustive() -> None:
    assert should_fetch_tier_exhaustive(
        corpus_chunks=0,
        estimated_chars=0,
        char_share=84_000,
    ) is False


def test_empty_tier_error_when_gold_has_rows() -> None:
    assert empty_tier_is_error(39, 0) is True
    assert empty_tier_is_error(39, 5) is False
    assert empty_tier_is_error(0, 0) is False


def test_missing_programme_type_is_listed() -> None:
    missing = missing_inventory_source_types(
        gold_counts_by_type={
            "policy_strategy": 35,
            "strategic_plan": 132,
            "project_donor_document": 0,
        },
        retrieved_types=["strategic_plan", "strategic_plan"],
    )
    assert missing == ["policy_strategy"]
