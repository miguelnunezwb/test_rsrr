"""Import reporting JSON into the editor Lakebase schema.

Notebook 09b calls this module. It copies sources, edit, coverage,
citation, and table JSON into Postgres. It adds a new run version.
It does not delete user versions, user drafts, or comments.
"""

from __future__ import annotations

import csv
import json
import os
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

import yaml

from rsrs.platform.runtime import find_repo_root, section_spec_path
from rsrs.reporting.artifacts import (
    STAGE_FILES,
    reporting_root,
    resolve_run_id,
    run_dir,
    stage_path,
)

SCHEMA_SQL_RELATIVE = Path("schemas") / "contracts" / "editor" / "lakebase.sql"
DEFAULT_PROJECT = "sirs-report-editor"
DEFAULT_BRANCH = "production"
DEFAULT_DATABASE = "databricks_postgres"
PSYCOPG_MISSING_MESSAGE = (
    "psycopg is not installed. From the repo root run `uv sync`. "
    "On Databricks Runtime, run the install cell in notebook 09b."
)
EDITOR_ENV_KEYS = frozenset(
    {
        "DATABASE_URL",
        "PGHOST",
        "PGPORT",
        "PGUSER",
        "PGPASSWORD",
        "PGDATABASE",
        "PGSSLMODE",
        "LAKEBASE_ENDPOINT",
        "REPORTING_RUN_ID",
    }
)
HOST_MISSING_MESSAGE = (
    "Could not resolve the Lakebase endpoint host. "
    "Set PGHOST to the endpoint host, or set DATABASE_URL."
)
CREATE_INDEX_NAME_RE = re.compile(
    r"^CREATE\s+INDEX\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z_][A-Za-z0-9_]*)",
    re.IGNORECASE | re.DOTALL,
)


def humanize_id(value: str) -> str:
    """Turn a snake_case id into a short heading."""
    parts = [part for part in str(value).split("_") if part]
    return " ".join(part[:1].upper() + part[1:] for part in parts)


def editor_schema_sql(repo_root: Path | None = None) -> str:
    """Return the editor Lakebase DDL text."""
    root = Path(repo_root) if repo_root is not None else find_repo_root()
    path = root / SCHEMA_SQL_RELATIVE
    return path.read_text(encoding="utf-8")


def country_names(repo_root: Path | None = None) -> dict[str, str]:
    """Return ISO country code to display name from countries.csv."""
    root = Path(repo_root) if repo_root is not None else find_repo_root()
    path = root / "!source_documents" / "countries.csv"
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            code = str(row.get("country_code") or "").strip().upper()
            name = str(row.get("country_name") or "").strip()
            if code:
                out[code] = name or code
    return out


def report_title(country: str, names: Mapping[str, str] | None = None) -> str:
    """Return the report title for one country code."""
    code = str(country).upper()
    label = (names or {}).get(code) or code
    return f"{label} School Infrastructure Report"


def load_section_spec(stem: str, repo_root: Path | None = None) -> dict[str, Any]:
    """Return one section YAML mapping."""
    path = section_spec_path(stem, repo_root)
    if not path.is_file():
        raise FileNotFoundError(f"Missing section spec: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"Section spec must be a mapping: {path}")
    return raw


def item_spec_yaml(item: Mapping[str, Any]) -> str:
    """Return YAML text for one paragraph or table spec mapping."""
    return yaml.dump(
        dict(item),
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
    )


def load_run_section_spec(
    *,
    reporting_dir: Path,
    run_id: str,
    country: str,
    stem: str,
    repo_root: Path,
) -> dict[str, Any]:
    """Return the section spec used for one reporting run.

    Prefers ``section_yaml.text`` from that section's ``run.json``.
    Falls back to the repo YAML file.
    """
    run_record = _read_optional_json(
        stage_path(reporting_dir, run_id, country, stem, "run")
    )
    section_yaml = run_record.get("section_yaml")
    text = ""
    if isinstance(section_yaml, Mapping):
        text = str(section_yaml.get("text") or "")
    if text.strip():
        parsed = yaml.safe_load(text)
        if isinstance(parsed, dict):
            return parsed
    return load_section_spec(stem, repo_root)


def _read_optional_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def list_country_codes(run_folder: Path) -> list[str]:
    """Return country folder names under one reporting run."""
    if not run_folder.is_dir():
        return []
    codes: list[str] = []
    for child in sorted(run_folder.iterdir()):
        if child.is_dir() and re.fullmatch(r"[A-Za-z]{2}", child.name):
            codes.append(child.name.upper())
    return codes


def list_section_stems(country_folder: Path) -> list[str]:
    """Return section folder stems that contain edit.json."""
    stems: list[str] = []
    if not country_folder.is_dir():
        return stems
    for child in sorted(country_folder.iterdir()):
        if child.is_dir() and (child / STAGE_FILES["edit"]).is_file():
            stems.append(child.name)
    return stems


def to_run_stamp(value: str | None = None) -> str:
    """Return a compact UTC stamp such as ``20261120T025800Z``."""
    if value:
        try:
            moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            moment = datetime.now(timezone.utc)
    else:
        moment = datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    else:
        moment = moment.astimezone(timezone.utc)
    return moment.strftime("%Y%m%dT%H%M%SZ")


@dataclass
class EditorImport:
    """Rows for one country in one reporting run."""

    report_id: str
    country_code: str
    title: str
    spec_version: str
    run_id: str
    version_name: str
    sources: dict[str, Any] | None = None
    sections: list[dict[str, Any]] = field(default_factory=list)
    sub_sections: list[dict[str, Any]] = field(default_factory=list)
    paragraphs: list[dict[str, Any]] = field(default_factory=list)
    tables: list[dict[str, Any]] = field(default_factory=list)
    citations: list[dict[str, Any]] = field(default_factory=list)
    coverage_questions: list[dict[str, Any]] = field(default_factory=list)
    coverage_summaries: list[dict[str, Any]] = field(default_factory=list)
    paragraph_markdown: dict[str, str] = field(default_factory=dict)
    table_markdown: dict[str, str] = field(default_factory=dict)


def build_country_import(
    *,
    reporting_dir: Path,
    run_id: str,
    country: str,
    repo_root: Path | None = None,
    names: Mapping[str, str] | None = None,
) -> EditorImport:
    """Build editor rows from reporting JSON and section YAML.

    Does not write to Postgres.
    """
    root = Path(repo_root) if repo_root is not None else find_repo_root()
    code = str(country).upper()
    country_folder = run_dir(reporting_dir, run_id) / code
    stems = list_section_stems(country_folder)
    if not stems:
        raise FileNotFoundError(
            f"No edit.json files under {country_folder}. "
            "Run notebook 09 before notebook 09b."
        )

    sources_raw = _read_optional_json(country_folder / "sources.json")
    first_spec: dict[str, Any] | None = None
    payload = EditorImport(
        report_id=code,
        country_code=code,
        title=report_title(code, names),
        spec_version="3.0-nov2026",
        run_id=run_id,
        version_name=to_run_stamp(run_id if "T" in run_id else None),
        sources=sources_raw or None,
    )
    stamps: list[str] = []

    for order, stem in enumerate(stems, start=1):
        spec = load_run_section_spec(
            reporting_dir=reporting_dir,
            run_id=run_id,
            country=code,
            stem=stem,
            repo_root=root,
        )
        if first_spec is None:
            first_spec = spec
        edit = _read_optional_json(
            stage_path(reporting_dir, run_id, code, stem, "edit")
        )
        coverage = _read_optional_json(
            stage_path(reporting_dir, run_id, code, stem, "coverage")
        )
        citations = _read_optional_json(
            stage_path(reporting_dir, run_id, code, stem, "citation_registry")
        )
        section_id = str(spec.get("section_id") or edit.get("section_id") or stem)
        title = str(spec.get("title") or edit.get("section_title") or section_id)
        section_pk = f"{code}:{section_id}"
        payload.sections.append(
            {
                "id": section_pk,
                "report_id": code,
                "section_id": section_id,
                "title": title,
                "spec_stem": stem,
                "sort_order": order,
            }
        )
        edit_subs = {
            str(item.get("sub_section_id") or ""): item
            for item in edit.get("sub_sections") or []
            if isinstance(item, Mapping)
        }
        coverage_by_sub = {
            str(item.get("sub_section_id") or ""): item
            for item in coverage.get("items") or []
            if isinstance(item, Mapping)
        }
        generated_at = None
        for item in coverage.get("items") or []:
            if not isinstance(item, Mapping):
                continue
            meta = item.get("_meta") if isinstance(item.get("_meta"), Mapping) else {}
            stamp = meta.get("call_ts_end") if isinstance(meta, Mapping) else None
            if stamp:
                generated_at = str(stamp)
                stamps.append(str(stamp))
        for cite in citations.get("citations") or []:
            if not isinstance(cite, Mapping):
                continue
            payload.citations.append(
                {
                    "report_id": code,
                    "citation_id": str(cite.get("citation_id") or ""),
                    "section_id": section_id,
                    "fact_id": cite.get("fact_id"),
                    "chunk_id": cite.get("chunk_id"),
                    "document_title": cite.get("document_title"),
                    "source_location": cite.get("source_location"),
                    "original_excerpt": cite.get("original_excerpt"),
                }
            )
        for sub_index, sub in enumerate(spec.get("sub_sections") or []):
            if not isinstance(sub, Mapping):
                continue
            sub_id = str(sub.get("id") or "")
            sub_pk = f"{section_pk}:{sub_id}"
            payload.sub_sections.append(
                {
                    "id": sub_pk,
                    "section_pk": section_pk,
                    "sub_section_id": sub_id,
                    "heading": humanize_id(sub_id),
                    "question": re.sub(
                        r"\s+", " ", str(sub.get("sub_section_question") or "")
                    ).strip(),
                    "sort_order": int(sub.get("order") or sub_index + 1),
                }
            )
            edit_sub = edit_subs.get(sub_id) or {}
            para_lookup = {
                str(p.get("paragraph_id") or ""): str(p.get("markdown") or "")
                for p in edit_sub.get("paragraphs") or []
                if isinstance(p, Mapping)
            }
            table_lookup = {
                str(t.get("table_id") or ""): t
                for t in edit_sub.get("tables") or []
                if isinstance(t, Mapping)
            }
            for p_index, para in enumerate(sub.get("paragraphs") or []):
                if not isinstance(para, Mapping):
                    continue
                para_id = str(para.get("id") or "")
                markdown = para_lookup.get(para_id, "")
                payload.paragraphs.append(
                    {
                        "id": f"{code}:{section_id}:{para_id}",
                        "sub_section_pk": sub_pk,
                        "section_id": section_id,
                        "sub_section_id": sub_id,
                        "paragraph_id": para_id,
                        "purpose": re.sub(
                            r"\s+", " ", str(para.get("purpose") or "")
                        ).strip(),
                        "original_markdown": markdown,
                        "coverage_generated_at": generated_at,
                        "sort_order": int(para.get("order") or p_index + 1),
                        "spec_yaml": item_spec_yaml(para),
                    }
                )
                payload.paragraph_markdown[para_id] = markdown
            for t_index, table in enumerate(sub.get("tables") or []):
                if not isinstance(table, Mapping):
                    continue
                table_id = str(table.get("id") or "")
                t = table_lookup.get(table_id) or {}
                markdown = str(t.get("markdown") or "")
                payload.tables.append(
                    {
                        "id": f"{code}:{section_id}:{table_id}",
                        "sub_section_pk": sub_pk,
                        "table_id": table_id,
                        "position": str(
                            table.get("position") or t.get("position") or ""
                        ),
                        "title": str(
                            t.get("title") or table.get("title") or table_id
                        ),
                        "markdown": markdown,
                        "sort_order": t_index + 1,
                        "spec_yaml": item_spec_yaml(table),
                    }
                )
                payload.table_markdown[table_id] = markdown
            cov_item = coverage_by_sub.get(sub_id) or {}
            for question in cov_item.get("question_coverage") or []:
                if not isinstance(question, Mapping):
                    continue
                payload.coverage_questions.append(
                    {
                        "report_id": code,
                        "paragraph_id": str(question.get("paragraph_id") or ""),
                        "sub_section_id": sub_id,
                        "paragraph_question": str(
                            question.get("paragraph_question") or ""
                        ),
                        "coverage_score": question.get("coverage_score"),
                        "coverage_label": question.get("coverage_label"),
                        "supported_information": json.dumps(
                            question.get("supported_information") or []
                        ),
                        "missing_information": json.dumps(
                            question.get("missing_information") or []
                        ),
                        "suggested_additional_information": json.dumps(
                            question.get("suggested_additional_information") or []
                        ),
                        "coverage_explanation": question.get("coverage_explanation"),
                        "usable_fact_ids": json.dumps(
                            question.get("usable_fact_ids") or []
                        ),
                    }
                )
            for summary in cov_item.get("paragraph_summaries") or []:
                if not isinstance(summary, Mapping):
                    continue
                payload.coverage_summaries.append(
                    {
                        "report_id": code,
                        "paragraph_id": str(summary.get("paragraph_id") or ""),
                        "sub_section_id": sub_id,
                        "paragraph_coverage_score": summary.get(
                            "paragraph_coverage_score"
                        ),
                        "paragraph_coverage_label": summary.get(
                            "paragraph_coverage_label"
                        ),
                        "paragraph_coverage_explanation": summary.get(
                            "paragraph_coverage_explanation"
                        ),
                    }
                )

    if first_spec and first_spec.get("yaml_format_version"):
        payload.spec_version = str(first_spec["yaml_format_version"])
    if stamps:
        payload.version_name = to_run_stamp(max(stamps))
    elif re.fullmatch(r"\d{8}T\d{6}Z(?:_\d+)?", run_id):
        payload.version_name = run_id.split("_")[0]
    return payload


def create_index_name(statement: str) -> str | None:
    """Return the index name from a CREATE INDEX statement, or None."""
    match = CREATE_INDEX_NAME_RE.match(statement.strip())
    if not match:
        return None
    return match.group(1)


def existing_editor_index_names(conn: Any) -> set[str]:
    """Return index names already present in schema editor."""
    rows = conn.execute(
        """
        SELECT c.relname
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'editor' AND c.relkind = 'i'
        """
    )
    fetched = rows.fetchall() if hasattr(rows, "fetchall") else rows
    return {row[0] for row in fetched}


def editor_schema_ready(conn: Any) -> bool:
    """Return True when schema editor already has the reports table."""
    rows = conn.execute(
        """
        SELECT 1
        FROM information_schema.tables
        WHERE table_schema = 'editor' AND table_name = 'reports'
        """
    )
    fetched = rows.fetchone() if hasattr(rows, "fetchone") else None
    return fetched is not None


def ensure_schema(conn: Any, repo_root: Path | None = None) -> None:
    """Create the editor schema and tables if they are missing.

    Skips DDL when editor.reports already exists. The app identity owns
    those tables. Creating an index requires ownership, so import must
    not re-run CREATE INDEX against the live schema.
    Skips CREATE INDEX when that index already exists.
    """
    if editor_schema_ready(conn):
        return
    existing_indexes = existing_editor_index_names(conn)
    for statement in editor_schema_sql(repo_root).split(";"):
        stmt = statement.strip()
        if not stmt:
            continue
        index_name = create_index_name(stmt)
        if index_name and index_name in existing_indexes:
            continue
        try:
            conn.execute(stmt)
        except Exception as exc:
            if index_name and "must be owner" in str(exc):
                raise RuntimeError(
                    "Cannot create index "
                    f"{index_name} on editor tables owned by the app identity. "
                    "Ask an app owner to apply schemas/contracts/editor/lakebase.sql."
                ) from exc
            raise


def _delete_structure(conn: Any, report_id: str) -> None:
    """Remove imported structure for one report. Keep versions and comments."""
    conn.execute(
        "DELETE FROM editor.coverage_questions WHERE report_id = %s",
        (report_id,),
    )
    conn.execute(
        "DELETE FROM editor.coverage_summaries WHERE report_id = %s",
        (report_id,),
    )
    conn.execute(
        "DELETE FROM editor.citations WHERE report_id = %s",
        (report_id,),
    )
    conn.execute(
        "DELETE FROM editor.sections WHERE report_id = %s",
        (report_id,),
    )


def apply_country_import(conn: Any, payload: EditorImport) -> str | None:
    """Write one country import. Return the new version id, or None if the stamp exists."""
    conn.execute(
        """
        INSERT INTO editor.reports (id, country_code, title, spec_version)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (id) DO UPDATE SET
          country_code = EXCLUDED.country_code,
          title = EXCLUDED.title,
          spec_version = EXCLUDED.spec_version
        """,
        (
            payload.report_id,
            payload.country_code,
            payload.title,
            payload.spec_version,
        ),
    )
    conn.execute(
        """
        INSERT INTO editor.report_runs (id, report_id, run_id, imported_at)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (report_id, run_id) DO NOTHING
        """,
        (
            str(uuid.uuid4()),
            payload.report_id,
            payload.run_id,
            datetime.now(timezone.utc),
        ),
    )
    if payload.sources is not None:
        conn.execute(
            """
            INSERT INTO editor.sources (report_id, run_id, sources_json)
            VALUES (%s, %s, %s)
            ON CONFLICT (report_id, run_id) DO UPDATE SET
              sources_json = EXCLUDED.sources_json
            """,
            (payload.report_id, payload.run_id, json.dumps(payload.sources)),
        )
    _delete_structure(conn, payload.report_id)
    for row in payload.sections:
        conn.execute(
            """
            INSERT INTO editor.sections
              (id, report_id, section_id, title, spec_stem, sort_order)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                row["id"],
                row["report_id"],
                row["section_id"],
                row["title"],
                row["spec_stem"],
                row["sort_order"],
            ),
        )
    for row in payload.sub_sections:
        conn.execute(
            """
            INSERT INTO editor.sub_sections
              (id, section_pk, sub_section_id, heading, question, sort_order)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                row["id"],
                row["section_pk"],
                row["sub_section_id"],
                row["heading"],
                row["question"],
                row["sort_order"],
            ),
        )
    for row in payload.paragraphs:
        conn.execute(
            """
            INSERT INTO editor.paragraphs
              (id, sub_section_pk, section_id, sub_section_id, paragraph_id,
               purpose, original_markdown, coverage_generated_at, sort_order,
               spec_yaml)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                row["id"],
                row["sub_section_pk"],
                row["section_id"],
                row["sub_section_id"],
                row["paragraph_id"],
                row["purpose"],
                row["original_markdown"],
                row["coverage_generated_at"],
                row["sort_order"],
                row.get("spec_yaml") or "",
            ),
        )
    for row in payload.tables:
        conn.execute(
            """
            INSERT INTO editor.tables
              (id, sub_section_pk, table_id, position, title, markdown, sort_order,
               spec_yaml)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                row["id"],
                row["sub_section_pk"],
                row["table_id"],
                row["position"],
                row["title"],
                row["markdown"],
                row["sort_order"],
                row.get("spec_yaml") or "",
            ),
        )
    for row in payload.citations:
        if not row["citation_id"]:
            continue
        conn.execute(
            """
            INSERT INTO editor.citations
              (report_id, citation_id, section_id, fact_id, chunk_id,
               document_title, source_location, original_excerpt)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (report_id, citation_id, section_id) DO UPDATE SET
              fact_id = EXCLUDED.fact_id,
              chunk_id = EXCLUDED.chunk_id,
              document_title = EXCLUDED.document_title,
              source_location = EXCLUDED.source_location,
              original_excerpt = EXCLUDED.original_excerpt
            """,
            (
                row["report_id"],
                row["citation_id"],
                row["section_id"],
                row["fact_id"],
                row["chunk_id"],
                row["document_title"],
                row["source_location"],
                row["original_excerpt"],
            ),
        )
    for row in payload.coverage_questions:
        conn.execute(
            """
            INSERT INTO editor.coverage_questions
              (report_id, paragraph_id, sub_section_id, paragraph_question,
               coverage_score, coverage_label, supported_information,
               missing_information, suggested_additional_information,
               coverage_explanation, usable_fact_ids)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                row["report_id"],
                row["paragraph_id"],
                row["sub_section_id"],
                row["paragraph_question"],
                row["coverage_score"],
                row["coverage_label"],
                row["supported_information"],
                row["missing_information"],
                row["suggested_additional_information"],
                row["coverage_explanation"],
                row["usable_fact_ids"],
            ),
        )
    for row in payload.coverage_summaries:
        conn.execute(
            """
            INSERT INTO editor.coverage_summaries
              (report_id, paragraph_id, sub_section_id,
               paragraph_coverage_score, paragraph_coverage_label,
               paragraph_coverage_explanation)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (report_id, paragraph_id, sub_section_id) DO UPDATE SET
              paragraph_coverage_score = EXCLUDED.paragraph_coverage_score,
              paragraph_coverage_label = EXCLUDED.paragraph_coverage_label,
              paragraph_coverage_explanation = EXCLUDED.paragraph_coverage_explanation
            """,
            (
                row["report_id"],
                row["paragraph_id"],
                row["sub_section_id"],
                row["paragraph_coverage_score"],
                row["paragraph_coverage_label"],
                row["paragraph_coverage_explanation"],
            ),
        )
    existing = conn.execute(
        """
        SELECT 1 FROM editor.report_versions
        WHERE report_id = %s AND name = %s
        """,
        (payload.report_id, payload.version_name),
    )
    row = existing.fetchone() if hasattr(existing, "fetchone") else None
    if row:
        return None
    version_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO editor.report_versions
          (id, report_id, name, source, owner_user_id, owner_email,
           paragraphs_json, tables_json, created_at)
        VALUES (%s, %s, %s, 'run', NULL, NULL, %s, %s, %s)
        """,
        (
            version_id,
            payload.report_id,
            payload.version_name,
            json.dumps(payload.paragraph_markdown),
            json.dumps(payload.table_markdown),
            datetime.now(timezone.utc),
        ),
    )
    return version_id


def import_reporting_run(
    conn: Any,
    *,
    repo_root: Path | None = None,
    run_id: str | None = None,
) -> list[str]:
    """Import every country in the latest reporting run.

    Returns country codes that were imported.
    Raises FileNotFoundError when no reporting run exists.
    """
    root = Path(repo_root) if repo_root is not None else find_repo_root()
    reporting_dir = reporting_root(root)
    resolved = resolve_run_id(reporting_dir, run_id)
    run_folder = run_dir(reporting_dir, resolved)
    if not run_folder.is_dir():
        raise FileNotFoundError(
            f"No reporting run at {run_folder}. Run notebook 09 first."
        )
    countries = list_country_codes(run_folder)
    if not countries:
        raise FileNotFoundError(
            f"No country folders under {run_folder}. Run notebook 09 first."
        )
    ensure_schema(conn, root)
    names = country_names(root)
    imported: list[str] = []
    for country in countries:
        payload = build_country_import(
            reporting_dir=reporting_dir,
            run_id=resolved,
            country=country,
            repo_root=root,
            names=names,
        )
        apply_country_import(conn, payload)
        imported.append(country)
    return imported


def lakebase_endpoint(
    project: str = DEFAULT_PROJECT,
    branch: str = DEFAULT_BRANCH,
    endpoint: str | None = None,
) -> str:
    """Return the Lakebase endpoint resource path."""
    if endpoint:
        return endpoint
    return f"projects/{project}/branches/{branch}/endpoints/primary"


def load_editor_env(repo_root: Path | None = None) -> list[str]:
    """Copy unset editor connection keys from `.env` files.

    Reads `{repo_root}/.env`, then `apps/report-editor/.env`.
    Does not overwrite keys that are already set.
    Returns the keys that were added.
    """
    root = Path(repo_root) if repo_root is not None else find_repo_root()
    loaded: list[str] = []
    for path in (root / ".env", root / "apps" / "report-editor" / ".env"):
        loaded.extend(_load_env_file(path))
    return loaded


def _load_env_file(path: Path) -> list[str]:
    if not path.is_file():
        return []
    added: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key not in EDITOR_ENV_KEYS or key in os.environ:
            continue
        os.environ[key] = val
        added.append(key)
    return added


def _import_psycopg() -> Any:
    try:
        import psycopg
    except ImportError as exc:
        raise ModuleNotFoundError(PSYCOPG_MISSING_MESSAGE) from exc
    return psycopg


def _workspace_client() -> Any:
    from databricks.sdk import WorkspaceClient

    return WorkspaceClient()


def lakebase_endpoint_host(
    client: Any, resource: str, host: str | None = None
) -> str:
    """Return PGHOST, or look up the host from the Lakebase endpoint."""
    if host:
        return host
    endpoint = client.postgres.get_endpoint(name=resource)
    status = getattr(endpoint, "status", None)
    hosts = getattr(status, "hosts", None) if status is not None else None
    resolved = getattr(hosts, "host", None) if hosts is not None else None
    if not resolved:
        raise RuntimeError(HOST_MISSING_MESSAGE)
    return str(resolved)


def connect_editor(
    *,
    project: str = DEFAULT_PROJECT,
    branch: str = DEFAULT_BRANCH,
    database: str = DEFAULT_DATABASE,
    endpoint: str | None = None,
) -> Any:
    """Return a psycopg connection to the editor database.

    Uses DATABASE_URL when that is set.
    Uses PGHOST, PGUSER, and PGPASSWORD when all three are set.
    Otherwise mints a Lakebase OAuth password with the Databricks SDK.
    Looks up the endpoint host when PGHOST is unset.
    """
    psycopg = _import_psycopg()

    database_url = os.environ.get("DATABASE_URL")
    if database_url:
        return psycopg.connect(database_url)
    host = os.environ.get("PGHOST")
    password = os.environ.get("PGPASSWORD")
    user = os.environ.get("PGUSER")
    dbname = os.environ.get("PGDATABASE") or database
    port = int(os.environ.get("PGPORT") or "5432")
    if host and password and user:
        return psycopg.connect(
            host=host,
            port=port,
            dbname=dbname,
            user=user,
            password=password,
            sslmode=os.environ.get("PGSSLMODE") or "require",
        )
    client = _workspace_client()
    resource = lakebase_endpoint(project, branch, endpoint)
    host = lakebase_endpoint_host(client, resource, host)
    credential = client.postgres.generate_database_credential(endpoint=resource)
    email = user
    if not email:
        me = client.current_user.me()
        email = me.user_name
        if not email and me.emails:
            email = me.emails[0].value
    if not email:
        raise RuntimeError("Cannot resolve a Postgres username for Lakebase.")
    return psycopg.connect(
        host=host,
        port=port,
        dbname=dbname,
        user=email,
        password=credential.token,
        sslmode="require",
    )


def import_latest_run(
    *,
    repo_root: Path | None = None,
    run_id: str | None = None,
    project: str = DEFAULT_PROJECT,
    branch: str = DEFAULT_BRANCH,
    database: str = DEFAULT_DATABASE,
    endpoint: str | None = None,
) -> list[str]:
    """Connect, import the reporting run, and close the connection."""
    load_editor_env(repo_root)
    conn = connect_editor(
        project=project,
        branch=branch,
        database=database,
        endpoint=endpoint,
    )
    try:
        countries = import_reporting_run(conn, repo_root=repo_root, run_id=run_id)
        conn.commit()
        return countries
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
