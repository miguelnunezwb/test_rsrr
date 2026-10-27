"""Unit tests for vector index sync decisions and document probes."""

from __future__ import annotations

import pytest

from rsrs.retrieval.index_sync import (
    IndexProbeError,
    NE_NATIONAL_ARRETE_ID,
    NE_PACTE_ID,
    SIRS_DOCUMENT_ID,
    assert_index_document_probes,
    gold_fingerprint,
    index_pipeline_failed,
    index_state_is_ready,
    search_rows_have_document,
    should_sync_index,
)


def test_fingerprint_changes_when_document_ids_change() -> None:
    same_count_old = gold_fingerprint(
        document_ids=["old-a", "old-b"],
        row_count=10,
        max_created_at="2026-10-04",
    )
    same_count_new = gold_fingerprint(
        document_ids=["old-a", "new-c"],
        row_count=10,
        max_created_at="2026-10-04",
    )
    assert same_count_old != same_count_new


def test_fingerprint_stable_for_same_ids_any_order() -> None:
    left = gold_fingerprint(
        document_ids=["b", "a"],
        row_count=2,
        max_created_at="t1",
    )
    right = gold_fingerprint(
        document_ids=["a", "b", "a"],
        row_count=2,
        max_created_at="t1",
    )
    assert left == right


def test_should_sync_when_last_fingerprint_is_missing() -> None:
    fp = gold_fingerprint(
        document_ids=["a"],
        row_count=1,
        max_created_at="t1",
    )
    assert should_sync_index(fp, None) is True
    assert should_sync_index(fp, "") is True


def test_should_not_sync_when_fingerprint_matches() -> None:
    fp = gold_fingerprint(
        document_ids=["a"],
        row_count=1,
        max_created_at="t1",
    )
    assert should_sync_index(fp, fp) is False


def test_index_state_helpers() -> None:
    assert index_state_is_ready("ONLINE") is True
    assert index_state_is_ready("ONLINE_NO_PENDING_UPDATE") is True
    assert index_state_is_ready("ONLINE_PIPELINE_FAILED") is False
    assert index_pipeline_failed("ONLINE_PIPELINE_FAILED") is True
    assert index_pipeline_failed("ONLINE") is False


def test_search_rows_have_document() -> None:
    rows = [{"document_id": NE_NATIONAL_ARRETE_ID}, {"document_id": "other"}]
    assert search_rows_have_document(rows, NE_NATIONAL_ARRETE_ID) is True
    assert search_rows_have_document(rows, SIRS_DOCUMENT_ID) is False


def test_probe_passes_when_new_docs_present_and_sirs_absent() -> None:
    assert_index_document_probes(
        index_state="ONLINE",
        institutional_rows=[{"document_id": NE_NATIONAL_ARRETE_ID}],
        policy_rows=[{"document_id": NE_PACTE_ID}],
        sirs_scan_rows=[{"document_id": "other"}],
    )


def test_probe_fails_when_arrete_missing() -> None:
    with pytest.raises(IndexProbeError, match="national arrete"):
        assert_index_document_probes(
            index_state="ONLINE",
            institutional_rows=[{"document_id": "other"}],
            policy_rows=[{"document_id": NE_PACTE_ID}],
            sirs_scan_rows=[],
        )


def test_probe_fails_when_sirs_still_present() -> None:
    with pytest.raises(IndexProbeError, match="SIRS"):
        assert_index_document_probes(
            index_state="ONLINE",
            institutional_rows=[{"document_id": NE_NATIONAL_ARRETE_ID}],
            policy_rows=[{"document_id": NE_PACTE_ID}],
            sirs_scan_rows=[{"document_id": SIRS_DOCUMENT_ID}],
        )


def test_probe_fails_when_index_not_ready() -> None:
    with pytest.raises(IndexProbeError, match="not ONLINE"):
        assert_index_document_probes(
            index_state="ONLINE_PIPELINE_FAILED",
            institutional_rows=[{"document_id": NE_NATIONAL_ARRETE_ID}],
            policy_rows=[{"document_id": NE_PACTE_ID}],
            sirs_scan_rows=[],
        )
