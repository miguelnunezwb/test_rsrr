"""Tests for country-level sources.json builders."""

from __future__ import annotations

from rsrs.reporting.artifacts import write_json, write_run_manifest
from rsrs.reporting.sources import (
    SOURCES_ARTIFACT_VERSION,
    build_sources_record,
    filter_uploaded_documents,
)


WRITING_STEPS = {
    2: "School Infrastructure Policy",
    3: "Construction Environment",
    4: "Financial Environment",
}


def _artifact(*, uploaded: list[dict], hits: dict[str, list[str]]) -> dict:
    chunks = {}
    for sub_id, doc_ids in hits.items():
        chunks[sub_id] = {
            "chunks": [{"document_id": doc_id} for doc_id in doc_ids]
        }
    return {
        "artifact_metadata": {"uploaded_documents": uploaded},
        "deduplicated_chunks": chunks,
    }


def test_filter_uploaded_documents_by_country_and_step() -> None:
    rows = [
        {
            "country": "gn",
            "step_number": 2,
            "document_id": "a",
            "document_title": "Plan",
            "source_path": "step_2/GN/a.pdf",
            "source_type": "policy_strategy",
        },
        {
            "country": "GN",
            "step_number": 3,
            "document_id": "b",
            "document_title": "Code",
        },
        {"country": "GN", "step_number": 2, "document_id": ""},
    ]
    docs = filter_uploaded_documents(rows, "GN", 2)
    assert [d["document_id"] for d in docs] == ["a"]
    assert docs[0]["document_title"] == "Plan"


def test_unused_upload_has_empty_matched_sections() -> None:
    uploaded = [
        {"document_id": "used", "document_title": "Used"},
        {"document_id": "unused", "document_title": "Unused law"},
    ]
    art_31 = _artifact(uploaded=uploaded, hits={"national": ["used"]})
    art_32 = _artifact(uploaded=uploaded, hits={"overview": []})
    record = build_sources_record(
        run_id="rid1",
        country="gn",
        writing_steps=WRITING_STEPS,
        sections=[
            {"section_id": "3.1", "step_number": 2, "artifact": art_31},
            {"section_id": "3.2", "step_number": 2, "artifact": art_32},
        ],
    )
    assert record["artifact_version"] == SOURCES_ARTIFACT_VERSION
    assert record["country"] == "GN"
    step = record["steps"][0]
    assert step["step_number"] == 2
    assert step["step_name"] == "School Infrastructure Policy"
    assert step["section_ids"] == ["3.1", "3.2"]
    by_id = {d["document_id"]: d for d in step["documents"]}
    assert by_id["used"]["matched_sections"] == ["3.1"]
    assert by_id["unused"]["matched_sections"] == []


def test_retrieved_id_missing_from_upload_is_kept() -> None:
    art = _artifact(
        uploaded=[{"document_id": "a", "document_title": "A"}],
        hits={"national": ["a", "ghost"]},
    )
    record = build_sources_record(
        run_id="rid1",
        country="GN",
        writing_steps=WRITING_STEPS,
        sections=[
            {"section_id": "3.1", "step_number": 2, "artifact": art},
        ],
    )
    by_id = {d["document_id"]: d for d in record["steps"][0]["documents"]}
    assert "ghost" in by_id
    assert by_id["ghost"]["matched_sections"] == ["3.1"]


def test_no_documents_step_has_empty_document_list() -> None:
    art = {
        "artifact_metadata": {
            "no_documents_for_step": True,
            "uploaded_documents": [],
        },
        "deduplicated_chunks": {"national": {"chunks": []}},
    }
    record = build_sources_record(
        run_id="rid1",
        country="GN",
        writing_steps=WRITING_STEPS,
        sections=[
            {"section_id": "4.1", "step_number": 3, "artifact": art},
        ],
    )
    assert record["steps"][0]["step_number"] == 3
    assert record["steps"][0]["documents"] == []


def test_old_retrieval_file_without_uploaded_list() -> None:
    art = {
        "artifact_metadata": {},
        "deduplicated_chunks": {
            "national": {"chunks": [{"document_id": "only"}]}
        },
    }
    record = build_sources_record(
        run_id="rid1",
        country="GN",
        writing_steps=WRITING_STEPS,
        sections=[
            {"section_id": "3.1", "step_number": 2, "artifact": art},
        ],
    )
    docs = record["steps"][0]["documents"]
    assert docs[0]["document_id"] == "only"
    assert docs[0]["matched_sections"] == ["3.1"]


def test_manifest_lists_country_sources_file(tmp_path) -> None:
    reporting = tmp_path / "reporting"
    run = reporting / "rid" / "GN"
    run.mkdir(parents=True)
    write_json(run / "sources.json", {"ok": True})
    write_json(run / "3_1" / "edit.json", {"ok": True})
    manifest = write_run_manifest(reporting, "rid")
    assert manifest["countries"][0]["files"] == ["sources.json"]
    assert "edit.json" in manifest["sections"][0]["files"]
