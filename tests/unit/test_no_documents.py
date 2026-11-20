"""Tests for empty country-and-step detection and reporting placeholders."""

from __future__ import annotations

from rsrs.reporting.no_documents import (
    NO_DOCUMENTS_TEXT,
    placeholder_artifacts,
    retrieval_has_no_documents,
)
from rsrs.retrieval.no_documents import (
    counts_by_country_step,
    no_document_steps,
    step_corpus_record,
)


def test_counts_and_empty_steps() -> None:
    counts = counts_by_country_step(
        [
            {"country": "gn", "step_number": 2, "documents": 3, "chunks": 10},
            {"country": "GN", "step_number": 2, "documents": 1, "chunks": 2},
            {"country": "GN", "step_number": 3, "documents": 0, "chunks": 0},
        ]
    )
    assert counts[("GN", 2)] == {"documents": 4, "chunks": 12}
    empty = no_document_steps(
        counts, countries=["GN"], step_numbers=[2, 3, 4]
    )
    assert empty == {("GN", 3), ("GN", 4)}
    rec = step_corpus_record(counts, "GN", 4)
    assert rec["no_documents_for_step"] is True
    assert rec["document_count"] == 0
    rec2 = step_corpus_record(counts, "GN", 2)
    assert rec2["no_documents_for_step"] is False
    assert rec2["document_count"] == 4


def test_retrieval_flag_missing_is_not_skip() -> None:
    assert retrieval_has_no_documents(None) is False
    assert retrieval_has_no_documents({}) is False
    assert retrieval_has_no_documents({"meta": {}}) is False
    assert retrieval_has_no_documents({"artifact_metadata": {}}) is False
    assert retrieval_has_no_documents({"meta": {"no_documents_for_step": False}}) is False
    assert retrieval_has_no_documents(
        {"artifact_metadata": {"no_documents_for_step": False}}
    ) is False
    assert retrieval_has_no_documents({"meta": {"no_documents_for_step": True}}) is True
    assert retrieval_has_no_documents(
        {"artifact_metadata": {"no_documents_for_step": True}}
    ) is True


def test_placeholder_covers_spec_paragraphs_and_tables() -> None:
    spec = {
        "section_id": "3.1",
        "title": "Institutions",
        "yaml_format_version": "3.0-nov2026",
        "sub_sections": [
            {
                "id": "national",
                "sub_section_question": "Who is responsible?",
                "paragraphs": [
                    {"id": "central_legal_instruments", "paragraph_questions": ["q1"]},
                    {"id": "central_actor_mandates"},
                ],
                "tables": [
                    {
                        "id": "mandates_table",
                        "title": "Mandates",
                        "position": "after_paragraph:central_actor_mandates",
                    }
                ],
            }
        ],
    }
    arts = placeholder_artifacts(spec=spec, country="GN", run_id="rid1")
    edit = arts["edit"]
    paras = edit["sub_sections"][0]["paragraphs"]
    assert [p["paragraph_id"] for p in paras] == [
        "central_legal_instruments",
        "central_actor_mandates",
    ]
    assert all(p["markdown"] == NO_DOCUMENTS_TEXT for p in paras)
    assert "[001]" not in paras[0]["markdown"]
    assert arts["table"]["tables"][0]["markdown"] == NO_DOCUMENTS_TEXT
    assert arts["extraction"]["counts"]["total_facts"] == 0
    assert arts["citation_registry"]["citations"] == []
    assert arts["coverage"]["items"][0]["question_coverage"][0][
        "coverage_explanation"
    ] == NO_DOCUMENTS_TEXT
    assert arts["edit"]["no_documents_for_step"] is True
