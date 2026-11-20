"""Index sync decisions and post-sync document probes.

These helpers tell notebook 07 when to refresh the vector index.
The index is a searchable catalog of document pages. Gold table
writes do not update it. A triggered index needs an explicit sync.

The helpers also check search rows for expected document ids.
They also say whether gold holds the documents the probes need.
They do not call Databricks. Unit tests run locally.
"""

from __future__ import annotations

from typing import Mapping, Sequence

READY_INDEX_STATES = frozenset({"ONLINE", "ONLINE_NO_PENDING_UPDATE"})
FAILED_PIPELINE_STATES = frozenset({"ONLINE_PIPELINE_FAILED"})

NE_NATIONAL_ARRETE_ID = "c8ed288f04b89d16258c88f6cb57513c"
NE_PACTE_ID = "299beb03b4791fc3e358d652bb8e29e6"
SIRS_DOCUMENT_ID = "46b64d918d11ffa471f0c690639d9821"


class IndexProbeError(RuntimeError):
    """Raised when the vector index catalog fails a document probe."""


def gold_fingerprint(
    *,
    document_ids: Sequence[str],
    row_count: int,
    max_created_at: str | None,
) -> str:
    """Build a stable fingerprint of gold retrieval content.

    Takes distinct document ids, the gold row count, and the latest
    created_at value as a string. Returns one string. The same gold
    content yields the same string. Row count alone is not enough,
    because new ids can replace old ids at the same count.
    """
    docs = "|".join(
        sorted({str(item).strip() for item in document_ids if str(item).strip()})
    )
    created = str(max_created_at or "").strip()
    return f"{int(row_count)}:{created}:{docs}"


def should_sync_index(gold_fp: str, last_sync_fp: str | None) -> bool:
    """Return True when the index catalog must be refreshed.

    Takes the current gold fingerprint and the last successful sync
    fingerprint. A missing last fingerprint means the catalog is
    unknown, so sync. Equal fingerprints mean gold content matches
    the last sync, so skip. Do not use row counts alone.
    """
    if not last_sync_fp:
        return True
    return gold_fp != last_sync_fp


def index_state_is_ready(state: str) -> bool:
    """Return True when the index state can serve search."""
    return str(state or "") in READY_INDEX_STATES


def index_pipeline_failed(state: str) -> bool:
    """Return True when the latest index update failed."""
    return str(state or "") in FAILED_PIPELINE_STATES


def search_rows_have_document(
    rows: Sequence[Mapping],
    document_id: str,
) -> bool:
    """Return True when any search row has this document id."""
    want = str(document_id or "").strip()
    if not want:
        return False
    return any(str(row.get("document_id") or "").strip() == want for row in rows)


def gold_has_probe_documents(
    gold_document_ids: Sequence[str],
    *,
    national_arrete_id: str = NE_NATIONAL_ARRETE_ID,
    pacte_id: str = NE_PACTE_ID,
) -> bool:
    """Return True when gold holds the Niger documents the probes look for.

    Takes the distinct document ids in the gold retrieval table. The
    probes search for the Niger national arrete and the Pacte. A test
    run that loaded only another country has neither, so the probes
    could never pass. Returns False in that case, and the notebook
    skips the probes instead of failing.
    """
    present = {str(item).strip() for item in gold_document_ids if str(item).strip()}
    return national_arrete_id in present and pacte_id in present


def assert_index_document_probes(
    *,
    index_state: str,
    institutional_rows: Sequence[Mapping],
    policy_rows: Sequence[Mapping],
    sirs_scan_rows: Sequence[Mapping],
    national_arrete_id: str = NE_NATIONAL_ARRETE_ID,
    pacte_id: str = NE_PACTE_ID,
    sirs_id: str = SIRS_DOCUMENT_ID,
) -> None:
    """Raise IndexProbeError unless the catalog holds the expected documents.

    Takes the index state and three search result lists. The
    institutional list must include the national arrete. The policy
    list must include the Pacte. The SIRS scan list must not include
    the SIRS form. The index must be ONLINE.
    """
    errors: list[str] = []
    if not index_state_is_ready(index_state):
        errors.append(f"index state {index_state!r} is not ONLINE")
    if not search_rows_have_document(institutional_rows, national_arrete_id):
        errors.append(
            "national arrete missing from institutional_organization search"
        )
    if not search_rows_have_document(policy_rows, pacte_id):
        errors.append("Pacte missing from policy_strategy search")
    if search_rows_have_document(sirs_scan_rows, sirs_id):
        errors.append("SIRS form still appears in search results")
    if errors:
        raise IndexProbeError("; ".join(errors))
