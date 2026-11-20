"""Build the country-level sources JSON for a reporting run.

Notebook 09 writes one file per country. Tests run locally with no Spark.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence

SOURCES_ARTIFACT_VERSION = "1.0"
SOURCES_FILENAME = "sources.json"


def _meta(artifact: Mapping[str, Any] | None) -> Mapping[str, Any]:
    """Return retrieval metadata from either 08 key."""
    if not artifact:
        return {}
    meta = artifact.get("artifact_metadata")
    if isinstance(meta, dict):
        return meta
    meta = artifact.get("meta")
    if isinstance(meta, dict):
        return meta
    return {}


def _doc_record(raw: Mapping[str, Any]) -> dict[str, str]:
    """Return the stable fields for one uploaded document."""
    return {
        "document_id": str(raw.get("document_id") or ""),
        "document_title": str(raw.get("document_title") or ""),
        "source_path": str(raw.get("source_path") or ""),
        "source_type": str(raw.get("source_type") or ""),
    }


def filter_uploaded_documents(
    rows: Iterable[Mapping[str, Any]],
    country: str,
    step_number: int,
) -> list[dict[str, str]]:
    """Return uploaded document rows for one country and step.

    Takes gold inventory rows with ``country``, ``step_number``, and
    ``document_id``. Skips rows with an empty id.
    Returns a list of document records. This function writes no files.
    """
    want_country = str(country).upper()
    want_step = int(step_number)
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in rows:
        try:
            step = int(raw.get("step_number"))
        except (TypeError, ValueError):
            continue
        if str(raw.get("country") or "").upper() != want_country:
            continue
        if step != want_step:
            continue
        rec = _doc_record(raw)
        doc_id = rec["document_id"]
        if not doc_id or doc_id in seen:
            continue
        seen.add(doc_id)
        out.append(rec)
    return out


def uploaded_rows_from_retrieval(
    artifact: Mapping[str, Any] | None,
) -> list[dict[str, str]]:
    """Return ``uploaded_documents`` from a retrieval artifact.

    Takes a retrieval JSON mapping, or None. A missing field is an empty
    list so older files still build. This function writes no files.
    """
    raw = _meta(artifact).get("uploaded_documents")
    if not isinstance(raw, list):
        return []
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        rec = _doc_record(item)
        doc_id = rec["document_id"]
        if not doc_id or doc_id in seen:
            continue
        seen.add(doc_id)
        out.append(rec)
    return out


def document_ids_from_retrieval(artifact: Mapping[str, Any] | None) -> set[str]:
    """Return document ids kept in ``deduplicated_chunks``.

    Takes a retrieval JSON mapping, or None. Includes parent and graph
    hits. This function writes no files.
    """
    if not artifact:
        return set()
    dedup = artifact.get("deduplicated_chunks")
    if not isinstance(dedup, Mapping):
        return set()
    ids: set[str] = set()
    for item in dedup.values():
        if not isinstance(item, Mapping):
            continue
        for chunk in item.get("chunks") or []:
            if not isinstance(chunk, Mapping):
                continue
            doc_id = str(chunk.get("document_id") or "")
            if doc_id:
                ids.add(doc_id)
    return ids


def build_sources_record(
    *,
    run_id: str,
    country: str,
    writing_steps: Mapping[int, str],
    sections: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Return the sources JSON object for one country.

    Takes the run id, country code, step display names, and one mapping
    per enabled section. Each section mapping needs ``section_id``,
    ``step_number``, and ``artifact``.
    Returns the object notebook 09 writes to ``sources.json``.
    This function writes no files.
    """
    by_step: dict[int, dict[str, Any]] = {}
    for item in sections:
        try:
            step = int(item.get("step_number"))
        except (TypeError, ValueError):
            continue
        section_id = str(item.get("section_id") or "")
        if not section_id:
            continue
        node = by_step.setdefault(
            step,
            {
                "section_ids": [],
                "artifacts": [],
            },
        )
        if section_id in node["section_ids"]:
            continue
        node["section_ids"].append(section_id)
        node["artifacts"].append(item.get("artifact") or {})

    steps_out: list[dict[str, Any]] = []
    for step in sorted(by_step):
        node = by_step[step]
        section_ids: list[str] = list(node["section_ids"])
        docs_by_id: dict[str, dict[str, Any]] = {}
        for artifact in node["artifacts"]:
            for rec in uploaded_rows_from_retrieval(artifact):
                docs_by_id.setdefault(rec["document_id"], dict(rec))
        matched: dict[str, list[str]] = {
            doc_id: [] for doc_id in docs_by_id
        }
        for artifact, section_id in zip(node["artifacts"], section_ids):
            for doc_id in document_ids_from_retrieval(artifact):
                if doc_id not in docs_by_id:
                    docs_by_id[doc_id] = {
                        "document_id": doc_id,
                        "document_title": "",
                        "source_path": "",
                        "source_type": "",
                    }
                    matched[doc_id] = []
                if section_id not in matched[doc_id]:
                    matched[doc_id].append(section_id)

        documents = []
        for rec in sorted(
            docs_by_id.values(),
            key=lambda row: (
                str(row.get("document_title") or "").lower(),
                str(row.get("document_id") or ""),
            ),
        ):
            doc_id = rec["document_id"]
            documents.append(
                {
                    **rec,
                    "matched_sections": list(matched.get(doc_id) or []),
                }
            )
        steps_out.append(
            {
                "step_number": step,
                "step_name": str(writing_steps.get(step) or ""),
                "section_ids": section_ids,
                "documents": documents,
            }
        )

    return {
        "artifact_version": SOURCES_ARTIFACT_VERSION,
        "run_id": run_id,
        "country": str(country).upper(),
        "steps": steps_out,
    }
