"""Placeholder reporting JSON when a country has no documents for a step."""

from __future__ import annotations

from typing import Any, Mapping

from rsrs.reporting.artifacts import STAGE_ARTIFACT_VERSION, stage_metadata

NO_DOCUMENTS_TEXT = "No documents are currently available for this analysis."


def _retrieval_meta(artifact: Mapping[str, Any]) -> Mapping[str, Any]:
    """Return the metadata object from a retrieval JSON mapping.

    Notebook 08 stores it as ``artifact_metadata``. Older tests may use
    ``meta``. A missing object is an empty dict.
    This function writes no files.
    """
    meta = artifact.get("artifact_metadata")
    if isinstance(meta, dict):
        return meta
    meta = artifact.get("meta")
    if isinstance(meta, dict):
        return meta
    return {}


def retrieval_has_no_documents(artifact: Mapping[str, Any] | None) -> bool:
    """Return True when retrieval JSON says this step has no documents.

    Takes a retrieval artifact mapping, or None. A missing field is False
    so older files still generate. This function writes no files.
    """
    if not artifact:
        return False
    return bool(_retrieval_meta(artifact).get("no_documents_for_step"))


def placeholder_artifacts(
    *,
    spec: Mapping[str, Any],
    country: str,
    run_id: str,
    prompt_meta_by_stage: Mapping[str, Mapping[str, str]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Return complete stage JSON for a section with no documents.

    Takes the section spec, country code, and run id. Optional prompt
    metadata is merged onto extract, coverage, table, write, and edit.
    Returns a dict keyed by stage file name without ``.json``.
    This function writes no files.
    """
    prompts = prompt_meta_by_stage or {}
    section_id = str(spec.get("section_id") or "")
    title = str(spec.get("title") or "")
    yaml_ver = str(spec.get("yaml_format_version") or "")
    run_meta = stage_metadata(run_id=run_id)
    sub_sections = list(spec.get("sub_sections") or [])

    extract_items = []
    coverage_items = []
    tables: list[dict[str, Any]] = []
    write_subs: list[dict[str, Any]] = []

    for sub in sub_sections:
        sub_id = str(sub.get("id") or "")
        extract_items.append(
            {
                "section_id": section_id,
                "sub_section_id": sub_id,
                "question": str(sub.get("sub_section_question") or ""),
                "facts": [],
                "evidence_chars": 0,
                "evidence_chunks": 0,
                "shard_count": 0,
            }
        )
        question_coverage = []
        paragraph_summaries = []
        paragraphs = []
        sub_tables = []
        for para in sub.get("paragraphs") or []:
            pid = str(para.get("id") or "")
            question_coverage.append(
                {
                    "paragraph_id": pid,
                    "paragraph_question": " ".join(
                        str(q) for q in (para.get("paragraph_questions") or [])
                    ),
                    "coverage_score": 0,
                    "coverage_label": "none",
                    "supported_information": [],
                    "missing_information": [NO_DOCUMENTS_TEXT],
                    "suggested_additional_information": [],
                    "coverage_explanation": NO_DOCUMENTS_TEXT,
                    "usable_fact_ids": [],
                }
            )
            paragraph_summaries.append(
                {
                    "paragraph_id": pid,
                    "paragraph_coverage_score": 0,
                    "paragraph_coverage_label": "none",
                    "paragraph_coverage_explanation": NO_DOCUMENTS_TEXT,
                }
            )
            paragraphs.append(
                {"paragraph_id": pid, "markdown": NO_DOCUMENTS_TEXT}
            )
        for table in sub.get("tables") or []:
            tbl = {
                "table_id": str(table.get("id") or ""),
                "title": str(table.get("title") or table.get("id") or ""),
                "position": str(table.get("position") or ""),
                "markdown": NO_DOCUMENTS_TEXT,
                "used_citation_ids": [],
                "_sub_section_id": sub_id,
            }
            tables.append(tbl)
            sub_tables.append(
                {k: v for k, v in tbl.items() if k != "_sub_section_id"}
            )
        coverage_items.append(
            {
                "sub_section_id": sub_id,
                "coverage_score": 0,
                "question_coverage": question_coverage,
                "paragraph_summaries": paragraph_summaries,
            }
        )
        write_subs.append(
            {
                "section_id": section_id,
                "section_title": title,
                "sub_section_id": sub_id,
                "paragraphs": paragraphs,
                "tables": sub_tables,
                "used_citation_ids": [],
            }
        )

    extraction = {
        "artifact_version": STAGE_ARTIFACT_VERSION,
        **run_meta,
        **dict(prompts.get("extract") or {}),
        "country": country,
        "section_id": section_id,
        "yaml_format_version": yaml_ver,
        "no_documents_for_step": True,
        "items": extract_items,
        "counts": {
            "total_sub_sections": len(extract_items),
            "total_facts": 0,
            "total_citations": 0,
        },
    }
    citations = {
        "artifact_version": STAGE_ARTIFACT_VERSION,
        **run_meta,
        "country": country,
        "section_id": section_id,
        "no_documents_for_step": True,
        "citations": [],
    }
    actors = {
        "artifact_version": STAGE_ARTIFACT_VERSION,
        **run_meta,
        "country": country,
        "section_id": section_id,
        "no_documents_for_step": True,
        "actors": [],
        "counts": {"total_actors": 0},
        "identity_gaps": [],
    }
    coverage = {
        "artifact_version": STAGE_ARTIFACT_VERSION,
        **run_meta,
        **dict(prompts.get("coverage") or {}),
        "country": country,
        "section_id": section_id,
        "no_documents_for_step": True,
        "items": coverage_items,
        "summary": {
            "sub_sections": {
                "count": len(coverage_items),
                "covered": 0,
                "minimal": 0,
                "partial": 0,
                "mostly": 0,
                "none": len(coverage_items),
                "mean": 0.0,
            },
            "overall": {
                "count": len(coverage_items),
                "covered": 0,
                "minimal": 0,
                "partial": 0,
                "mostly": 0,
                "none": len(coverage_items),
                "mean": 0.0,
            },
        },
    }
    table = {
        "artifact_version": STAGE_ARTIFACT_VERSION,
        **run_meta,
        **dict(prompts.get("table") or {}),
        "country": country,
        "section_id": section_id,
        "no_documents_for_step": True,
        "tables": tables,
        "used_citation_ids": [],
    }
    write = {
        "artifact_version": STAGE_ARTIFACT_VERSION,
        **run_meta,
        **dict(prompts.get("write") or {}),
        "country": country,
        "section_id": section_id,
        "section_title": title,
        "no_documents_for_step": True,
        "sub_sections": write_subs,
        "used_citation_ids": [],
        "introduction_assignments": {},
    }
    edit = {
        "artifact_version": STAGE_ARTIFACT_VERSION,
        **run_meta,
        **dict(prompts.get("edit") or {}),
        "country": country,
        "section_id": section_id,
        "section_title": title,
        "no_documents_for_step": True,
        "sub_sections": write_subs,
        "used_citation_ids": [],
    }
    return {
        "extraction": extraction,
        "citation_registry": citations,
        "actor_registry": actors,
        "coverage": coverage,
        "table": table,
        "write": write,
        "edit": edit,
    }
