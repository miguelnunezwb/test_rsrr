"""Evidence-tier size rules for notebook 08.

These helpers choose exhaustive SQL versus filtered ANN. They also
flag an empty tier when gold still has chunks for that type. They
do not call Databricks. Unit tests run locally.
"""

from __future__ import annotations

from typing import Mapping, Sequence

DEFAULT_MAX_EXHAUSTIVE_CHUNKS = 50


def estimate_tier_chars(corpus_chunks: int, mean_chars: int) -> int:
    """Estimate total characters for a tier corpus.

    Takes the gold chunk count for the tier types and a mean character
    length for those rows. Returns chunk count times mean length.
    """
    return max(0, int(corpus_chunks)) * max(0, int(mean_chars))


def should_fetch_tier_exhaustive(
    *,
    corpus_chunks: int,
    estimated_chars: int,
    char_share: int,
    max_exhaustive_chunks: int = DEFAULT_MAX_EXHAUSTIVE_CHUNKS,
) -> bool:
    """Return True when the tier should load every gold row with SQL.

    Takes the gold chunk count, the estimated character total, and the
    tier character share. Small corpora (50 chunks or fewer) always
    use SQL. Larger corpora use SQL only when the estimate fits the
    share. An empty corpus returns False.
    """
    n = int(corpus_chunks)
    if n <= 0:
        return False
    if n <= int(max_exhaustive_chunks):
        return True
    return int(estimated_chars) <= int(char_share)


def empty_tier_is_error(corpus_chunks: int, retrieved_chunks: int) -> bool:
    """Return True when gold has tier chunks but retrieval kept none.

    Takes the gold chunk count for the tier and the number of retrieved
    chunks. Gold with rows and zero retrieved rows is a failed run.
    """
    return int(corpus_chunks) > 0 and int(retrieved_chunks) == 0


def missing_inventory_source_types(
    *,
    gold_counts_by_type: Mapping[str, int],
    retrieved_types: Sequence[str],
) -> list[str]:
    """Return gold source types that have chunks but no retrieved row.

    Takes gold counts keyed by source_type and the source_type values
    already retrieved. Returns the missing types in gold-key order.
    """
    present = {str(item) for item in retrieved_types if item}
    missing: list[str] = []
    for source_type, count in gold_counts_by_type.items():
        if int(count or 0) > 0 and str(source_type) not in present:
            missing.append(str(source_type))
    return missing
