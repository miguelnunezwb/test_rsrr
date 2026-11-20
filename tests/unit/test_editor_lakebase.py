"""Tests for editor Lakebase import row builders."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from rsrs.publishing.editor_lakebase import (
    build_country_import,
    connect_editor,
    create_index_name,
    ensure_schema,
    humanize_id,
    lakebase_endpoint_host,
    load_editor_env,
    report_title,
    to_run_stamp,
    _import_psycopg,
)
from rsrs.reporting.artifacts import write_json, write_latest


def _spec(tmp_path: Path) -> None:
    spec_dir = tmp_path / "assets" / "specifications" / "sections"
    spec_dir.mkdir(parents=True)
    (spec_dir / "3_1.yml").write_text(
        "\n".join(
            [
                'yaml_format_version: "3.0-nov2026"',
                'section_id: "3.1"',
                "step_number: 2",
                'title: "School Infrastructure Institutional Framework"',
                "sub_sections:",
                "  - id: national_central_mandates",
                "    order: 1",
                '    sub_section_question: "What are national roles?"',
                "    paragraphs:",
                "      - id: central_legal_instruments",
                "        order: 1",
                "        purpose: Identify legal instruments.",
                "    tables:",
                "      - id: sample_table",
                "        position: after_paragraph:central_legal_instruments",
                "        title: Sample table",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (tmp_path / "src" / "rsrs").mkdir(parents=True)
    (tmp_path / "assets" / "prompts").mkdir(parents=True)
    (tmp_path / "assets" / "prompts" / "registry.yml").write_text(
        "prompts: {}\n", encoding="utf-8"
    )
    (tmp_path / "setup.py").write_text("# test root\n", encoding="utf-8")


def test_humanize_and_title() -> None:
    assert humanize_id("national_central_mandates") == "National Central Mandates"
    assert report_title("GN", {"GN": "Guinea"}) == (
        "Guinea School Infrastructure Report"
    )


def test_to_run_stamp_compact() -> None:
    assert to_run_stamp("2026-11-20T02:58:00+00:00") == "20261120T025800Z"


def test_build_country_import_from_reporting_json(tmp_path: Path) -> None:
    _spec(tmp_path)
    reporting = tmp_path / ".local_data" / "gold_artifacts" / "reporting"
    run_id = "20261120T025800Z"
    section_dir = reporting / run_id / "GN" / "3_1"
    section_dir.mkdir(parents=True)
    write_json(
        section_dir / "edit.json",
        {
            "country": "GN",
            "section_id": "3.1",
            "sub_sections": [
                {
                    "sub_section_id": "national_central_mandates",
                    "paragraphs": [
                        {
                            "paragraph_id": "central_legal_instruments",
                            "markdown": "The ministry is named.[^citation-001]",
                        }
                    ],
                    "tables": [
                        {
                            "table_id": "sample_table",
                            "title": "Sample table",
                            "markdown": "| A | B |",
                        }
                    ],
                }
            ],
        },
    )
    write_json(
        section_dir / "citation_registry.json",
        {
            "citations": [
                {
                    "citation_id": "citation-001",
                    "document_title": "Decree",
                    "original_excerpt": "SNIES",
                }
            ]
        },
    )
    write_json(
        section_dir / "coverage.json",
        {
            "items": [
                {
                    "sub_section_id": "national_central_mandates",
                    "_meta": {"call_ts_end": "2026-11-20T03:00:00+00:00"},
                    "question_coverage": [
                        {
                            "paragraph_id": "central_legal_instruments",
                            "paragraph_question": "What are national roles?",
                            "coverage_score": 0.8,
                            "coverage_label": "partial",
                            "supported_information": ["a"],
                            "missing_information": [],
                            "suggested_additional_information": [],
                            "usable_fact_ids": ["f1"],
                        }
                    ],
                    "paragraph_summaries": [
                        {
                            "paragraph_id": "central_legal_instruments",
                            "paragraph_coverage_score": 0.8,
                            "paragraph_coverage_label": "partial",
                            "paragraph_coverage_explanation": "Some gaps.",
                        }
                    ],
                }
            ]
        },
    )
    write_json(
        reporting / run_id / "GN" / "sources.json",
        {
            "country": "GN",
            "steps": [
                {
                    "step_number": 2,
                    "step_name": "School Infrastructure Policy",
                    "documents": [
                        {
                            "document_id": "d1",
                            "document_title": "Decree",
                            "matched_sections": ["3.1"],
                        }
                    ],
                }
            ],
        },
    )
    write_latest(reporting, run_id)
    payload = build_country_import(
        reporting_dir=reporting,
        run_id=run_id,
        country="gn",
        repo_root=tmp_path,
        names={"GN": "Guinea"},
    )
    assert payload.report_id == "GN"
    assert payload.title.startswith("Guinea")
    assert payload.sections[0]["section_id"] == "3.1"
    assert payload.paragraphs[0]["id"] == "GN:3.1:central_legal_instruments"
    assert payload.paragraphs[0]["paragraph_id"] == "central_legal_instruments"
    assert "ministry is named" in payload.paragraphs[0]["original_markdown"]
    assert "id: central_legal_instruments" in payload.paragraphs[0]["spec_yaml"]
    assert "Identify legal instruments." in payload.paragraphs[0]["spec_yaml"]
    assert payload.tables[0]["id"] == "GN:3.1:sample_table"
    assert payload.tables[0]["table_id"] == "sample_table"
    assert "id: sample_table" in payload.tables[0]["spec_yaml"]
    assert payload.citations[0]["citation_id"] == "citation-001"
    assert payload.coverage_questions[0]["coverage_label"] == "partial"
    assert json.loads(payload.coverage_questions[0]["usable_fact_ids"]) == ["f1"]
    assert payload.sources["steps"][0]["step_name"] == "School Infrastructure Policy"
    assert payload.version_name == "20261120T030000Z"
    assert payload.paragraph_markdown["central_legal_instruments"]


def test_build_country_import_prefers_run_json_yaml(tmp_path: Path) -> None:
    _spec(tmp_path)
    reporting = tmp_path / ".local_data" / "gold_artifacts" / "reporting"
    run_id = "20261120T025800Z"
    section_dir = reporting / run_id / "GN" / "3_1"
    section_dir.mkdir(parents=True)
    write_json(
        section_dir / "edit.json",
        {
            "country": "GN",
            "section_id": "3.1",
            "sub_sections": [
                {
                    "sub_section_id": "national_central_mandates",
                    "paragraphs": [
                        {
                            "paragraph_id": "central_legal_instruments",
                            "markdown": "The ministry is named.",
                        }
                    ],
                    "tables": [
                        {
                            "table_id": "sample_table",
                            "title": "Sample table",
                            "markdown": "| A | B |",
                        }
                    ],
                }
            ],
        },
    )
    write_json(
        section_dir / "run.json",
        {
            "section_yaml": {
                "path": "assets/specifications/sections/3_1.yml",
                "text": "\n".join(
                    [
                        'yaml_format_version: "3.0-nov2026"',
                        'section_id: "3.1"',
                        'title: "From run.json"',
                        "sub_sections:",
                        "  - id: national_central_mandates",
                        "    order: 1",
                        '    sub_section_question: "What are national roles?"',
                        "    paragraphs:",
                        "      - id: central_legal_instruments",
                        "        order: 1",
                        "        purpose: Purpose from run.json.",
                        "    tables:",
                        "      - id: sample_table",
                        "        position: after_paragraph:central_legal_instruments",
                        "        title: Table from run.json",
                    ]
                )
                + "\n",
            }
        },
    )
    payload = build_country_import(
        reporting_dir=reporting,
        run_id=run_id,
        country="GN",
        repo_root=tmp_path,
        names={"GN": "Guinea"},
    )
    assert payload.sections[0]["title"] == "From run.json"
    assert "Purpose from run.json." in payload.paragraphs[0]["spec_yaml"]
    assert "title: Table from run.json" in payload.tables[0]["spec_yaml"]


def test_import_psycopg_missing_message(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "psycopg", None)
    with pytest.raises(ModuleNotFoundError, match="uv sync"):
        _import_psycopg()


def test_load_editor_env_reads_unset_keys(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / ".env").write_text(
        "DATABASE_URL=postgres://local/editor\nOPENAI_API_KEY=secret\n",
        encoding="utf-8",
    )
    app_dir = tmp_path / "apps" / "report-editor"
    app_dir.mkdir(parents=True)
    (app_dir / ".env").write_text(
        "PGHOST=from-app\nDATABASE_URL=postgres://ignored/db\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("PGHOST", raising=False)
    loaded = load_editor_env(tmp_path)
    assert "DATABASE_URL" in loaded
    assert os.environ["DATABASE_URL"] == "postgres://local/editor"
    assert os.environ["PGHOST"] == "from-app"
    assert "OPENAI_API_KEY" not in loaded


def test_lakebase_endpoint_host_uses_override() -> None:
    assert lakebase_endpoint_host(MagicMock(), "resource", "given-host") == "given-host"


def test_lakebase_endpoint_host_looks_up_endpoint() -> None:
    client = MagicMock()
    client.postgres.get_endpoint.return_value.status.hosts.host = "ep.example"
    resource = "projects/x/branches/y/endpoints/primary"
    assert lakebase_endpoint_host(client, resource) == "ep.example"
    client.postgres.get_endpoint.assert_called_once_with(name=resource)


def test_lakebase_endpoint_host_missing() -> None:
    client = MagicMock()
    client.postgres.get_endpoint.return_value.status.hosts.host = None
    with pytest.raises(RuntimeError, match="Could not resolve"):
        lakebase_endpoint_host(client, "resource")


def test_connect_editor_uses_looked_up_host(monkeypatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("PGHOST", raising=False)
    monkeypatch.delenv("PGPASSWORD", raising=False)
    monkeypatch.delenv("PGUSER", raising=False)
    fake_psycopg = MagicMock()
    fake_conn = object()
    fake_psycopg.connect.return_value = fake_conn
    client = MagicMock()
    client.postgres.get_endpoint.return_value.status.hosts.host = "ep.example"
    client.postgres.generate_database_credential.return_value.token = "tok"
    me = MagicMock()
    me.user_name = "user@example.com"
    me.emails = []
    client.current_user.me.return_value = me
    monkeypatch.setattr(
        "rsrs.publishing.editor_lakebase._import_psycopg", lambda: fake_psycopg
    )
    monkeypatch.setattr(
        "rsrs.publishing.editor_lakebase._workspace_client", lambda: client
    )
    conn = connect_editor()
    assert conn is fake_conn
    kwargs = fake_psycopg.connect.call_args.kwargs
    assert kwargs["host"] == "ep.example"
    assert kwargs["user"] == "user@example.com"
    assert kwargs["password"] == "tok"


def test_create_index_name_parses_if_not_exists() -> None:
    stmt = (
        "CREATE INDEX IF NOT EXISTS comments_version_idx\n"
        "  ON editor.comments (report_id, version_id, paragraph_id)"
    )
    assert create_index_name(stmt) == "comments_version_idx"
    assert create_index_name("CREATE SCHEMA IF NOT EXISTS editor") is None


def test_ensure_schema_skips_existing_indexes(tmp_path: Path) -> None:
    sql = "\n".join(
        [
            "CREATE SCHEMA IF NOT EXISTS editor;",
            "CREATE TABLE IF NOT EXISTS editor.comments (id TEXT PRIMARY KEY);",
            "CREATE INDEX IF NOT EXISTS comments_version_idx ON editor.comments (id);",
            "CREATE INDEX IF NOT EXISTS comments_thread_idx ON editor.comments (id);",
        ]
    )
    schema_dir = tmp_path / "schemas" / "contracts" / "editor"
    schema_dir.mkdir(parents=True)
    (schema_dir / "lakebase.sql").write_text(sql + "\n", encoding="utf-8")
    conn = MagicMock()
    result = MagicMock()
    result.fetchone.return_value = None
    result.fetchall.return_value = [("comments_version_idx",)]
    conn.execute.return_value = result
    ensure_schema(conn, repo_root=tmp_path)
    executed = [call.args[0] for call in conn.execute.call_args_list]
    create_index_sql = [
        stmt for stmt in executed if "CREATE INDEX" in str(stmt).upper()
    ]
    assert create_index_sql == [
        "CREATE INDEX IF NOT EXISTS comments_thread_idx ON editor.comments (id)"
    ]


def test_ensure_schema_skips_when_reports_table_exists(tmp_path: Path) -> None:
    schema_dir = tmp_path / "schemas" / "contracts" / "editor"
    schema_dir.mkdir(parents=True)
    (schema_dir / "lakebase.sql").write_text(
        "CREATE INDEX IF NOT EXISTS comments_thread_idx ON editor.comments (id);\n",
        encoding="utf-8",
    )
    conn = MagicMock()
    conn.execute.return_value.fetchone.return_value = (1,)
    ensure_schema(conn, repo_root=tmp_path)
    executed = [call.args[0] for call in conn.execute.call_args_list]
    assert len(executed) == 1
    assert "information_schema.tables" in executed[0]
    assert not any("CREATE INDEX" in str(stmt).upper() for stmt in executed)
