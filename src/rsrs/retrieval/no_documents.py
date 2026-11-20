"""Detect when a country and writing step have no gold documents.

Notebook 08 uses these helpers to skip vector search. Tests run locally
with no Spark.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence

CountRow = Mapping[str, Any]
StepCounts = dict[tuple[str, int], dict[str, int]]


def counts_by_country_step(rows: Iterable[CountRow]) -> StepCounts:
    """Sum document and chunk counts by country and step.

    Takes rows with ``country``, ``step_number``, ``documents``, and
    ``chunks``. Missing numeric fields count as zero.
    Returns a dict keyed by ``(COUNTRY, step_number)``.
    This function writes no files.
    """
    out: StepCounts = {}
    for raw in rows:
        country = str(raw.get("country") or "").upper()
        if not country:
            continue
        try:
            step = int(raw.get("step_number"))
        except (TypeError, ValueError):
            continue
        key = (country, step)
        prev = out.get(key, {"documents": 0, "chunks": 0})
        out[key] = {
            "documents": prev["documents"] + int(raw.get("documents") or 0),
            "chunks": prev["chunks"] + int(raw.get("chunks") or 0),
        }
    return out


def no_document_steps(
    counts: Mapping[tuple[str, int], Mapping[str, int]],
    *,
    countries: Sequence[str],
    step_numbers: Sequence[int],
) -> set[tuple[str, int]]:
    """Return country and step pairs that have no gold documents.

    Takes counts from :func:`counts_by_country_step`. Also takes the
    countries and step numbers this run expects. A missing pair counts
    as empty. Returns a set of ``(COUNTRY, step_number)``.
    This function writes no files.
    """
    empty: set[tuple[str, int]] = set()
    for country in countries:
        code = str(country).upper()
        for step in step_numbers:
            rec = counts.get((code, int(step)), {"documents": 0, "chunks": 0})
            docs = int(rec.get("documents") or 0)
            chunks = int(rec.get("chunks") or 0)
            if docs == 0 and chunks == 0:
                empty.add((code, int(step)))
    return empty


def step_corpus_record(
    counts: Mapping[tuple[str, int], Mapping[str, int]],
    country: str,
    step_number: int,
) -> dict[str, Any]:
    """Return the retrieval-JSON corpus fields for one country and step.

    Takes counts from :func:`counts_by_country_step`.
    Returns ``no_documents_for_step``, ``document_count``, and
    ``chunk_count``. A missing pair is empty.
    This function writes no files.
    """
    rec = counts.get(
        (str(country).upper(), int(step_number)),
        {"documents": 0, "chunks": 0},
    )
    documents = int(rec.get("documents") or 0)
    chunks = int(rec.get("chunks") or 0)
    return {
        "no_documents_for_step": documents == 0 and chunks == 0,
        "document_count": documents,
        "chunk_count": chunks,
    }
