"""Save a timestamped copy of a publish run.

Copies Gold markdown, Gold Word files, section YAML, and prompt files
into ``.local_data/runs/{timestamp}/``. Writes ``manifest.json`` with
the prompt ids, file paths, and fingerprints from notebook 09.
The latest Gold files stay in ``.local_data/gold/``.
Prompt and YAML files come from the embedded text in the reporting run JSON.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import yaml

from rsrs.reporting.artifacts import (
    reporting_root as default_reporting_root,
    resolve_run_id,
    stage_path,
)

_SUCCESS = {"DONE", "SKIPPED"}
RUNS_RELATIVE = Path(".local_data") / "runs"


@dataclass(frozen=True)
class PublishSnapshot:
    """One saved publish run folder.

    Holds the folder path, how many country and section pairs were copied,
    and how many distinct prompt ids were copied.
    """

    run_dir: Path
    section_count: int
    prompt_count: int


def save_publish_snapshot(
    *,
    repo_root: Path,
    countries: list[str],
    section_stems: list[str],
    gold_markdown_dir: Path,
    gold_docx_dir: Path,
    section_status: Mapping[tuple[str, str], str],
    coverage_status: Mapping[tuple[str, str], str],
    run_timestamp: datetime | None = None,
    reporting_dir: Path | None = None,
    reporting_run_id: str | None = None,
) -> PublishSnapshot | None:
    """Copy successful Gold outputs and the prompts that produced them.

    Takes the repo root, enabled countries, and Gold filename stems such as
    ``3_1``. Takes the Gold markdown and docx directories. Takes status maps
    keyed by ``(country, section_stem)``. Status ``DONE`` or ``SKIPPED`` is
    copied. Other statuses are left out.
    Takes an optional UTC timestamp. When omitted, uses the current UTC time.
    Reads ``run.json`` from the reporting folder notebook 09 wrote.
    Prompt and YAML files are written from the text stored in that record.
    Returns a :class:`PublishSnapshot`. Returns ``None`` when no section
    succeeded.
    Raises ``FileNotFoundError`` when a successful section is missing a Gold
    file or its reporting run record.
    Raises ``ValueError`` when a run record or a prompt path has a bad shape.
    """
    selected = _selected_sections(countries, section_stems, section_status)
    if not selected:
        return None

    root = Path(repo_root).resolve()
    stamp = _stamp(run_timestamp)
    runs_root = root / RUNS_RELATIVE
    runs_root.mkdir(parents=True, exist_ok=True)
    dest = _unique_run_dir(runs_root, stamp)
    dest.mkdir()
    try:
        manifest = _write_snapshot(
            dest=dest,
            repo_root=root,
            stamp=dest.name,
            selected=selected,
            gold_markdown_dir=Path(gold_markdown_dir),
            gold_docx_dir=Path(gold_docx_dir),
            section_status=section_status,
            coverage_status=coverage_status,
            reporting_dir=reporting_dir,
            reporting_run_id=reporting_run_id,
        )
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        raise

    prompt_ids = {
        item["prompt_id"]
        for section in manifest["sections"]
        for item in section["prompts"]
    }
    return PublishSnapshot(
        run_dir=dest,
        section_count=len(manifest["sections"]),
        prompt_count=len(prompt_ids),
    )


def _selected_sections(
    countries: list[str],
    section_stems: list[str],
    section_status: Mapping[tuple[str, str], str],
) -> list[tuple[str, str]]:
    """Return country and section pairs whose section status succeeded."""
    selected: list[tuple[str, str]] = []
    for country in countries:
        for stem in section_stems:
            status = section_status.get((country, stem), "NOT_RUN")
            if status in _SUCCESS:
                selected.append((country, stem))
    return selected


def _stamp(run_timestamp: datetime | None) -> str:
    """Return a UTC folder name such as ``20261002T061200Z``."""
    moment = run_timestamp or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    else:
        moment = moment.astimezone(timezone.utc)
    return moment.strftime("%Y%m%dT%H%M%SZ")


def _unique_run_dir(runs_root: Path, stamp: str) -> Path:
    """Return a run folder path that does not already exist."""
    candidate = runs_root / stamp
    if not candidate.exists():
        return candidate
    number = 2
    while (runs_root / f"{stamp}_{number}").exists():
        number += 1
    return runs_root / f"{stamp}_{number}"


def _write_snapshot(
    *,
    dest: Path,
    repo_root: Path,
    stamp: str,
    selected: list[tuple[str, str]],
    gold_markdown_dir: Path,
    gold_docx_dir: Path,
    section_status: Mapping[tuple[str, str], str],
    coverage_status: Mapping[tuple[str, str], str],
    reporting_dir: Path | None,
    reporting_run_id: str | None,
) -> dict[str, Any]:
    """Copy files into ``dest`` and write ``manifest.json``.

    Returns the manifest mapping that was written.
    """
    reports = reporting_dir or default_reporting_root(repo_root)
    run_id = resolve_run_id(reports, reporting_run_id)
    registry_prompts: dict[str, dict[str, Any]] = {}

    sections: list[dict[str, Any]] = []
    for country, stem in selected:
        record_path = stage_path(reports, run_id, country, stem, "run")
        record = _load_run_record(record_path)
        yaml_rel = _write_section_yaml(dest, record, stem)

        cov_status = coverage_status.get((country, stem), "NOT_RUN")
        markdown_rels, docx_rels = _copy_outputs(
            dest=dest,
            country=country,
            stem=stem,
            gold_markdown_dir=gold_markdown_dir,
            gold_docx_dir=gold_docx_dir,
            include_coverage=cov_status in _SUCCESS,
        )
        prompts = _write_embedded_prompts(dest, record)
        for item in prompts:
            registry_prompts[item["prompt_id"]] = {
                "file": item["file"].removeprefix("prompts/"),
                "components": [
                    part.removeprefix("prompts/") for part in item["components"]
                ],
                "status": item.get("status") or "active",
            }
        yaml_format_version = record.get("yaml_format_version", "")
        sections.append(
            {
                "country": country,
                "section_stem": stem,
                "section_status": section_status.get((country, stem), "NOT_RUN"),
                "coverage_status": cov_status,
                "section_yaml": yaml_rel,
                "yaml_format_version": (
                    yaml_format_version if isinstance(yaml_format_version, str) else ""
                ),
                "markdown": markdown_rels,
                "docx": docx_rels,
                "prompts": prompts,
            }
        )
    _write_generated_registry(dest, registry_prompts)

    manifest = {
        "run_timestamp": stamp,
        "registry": "prompts/registry.yml",
        "sections": sections,
    }
    _write_json(dest / "manifest.json", manifest)
    return manifest


def _copy_outputs(
    *,
    dest: Path,
    country: str,
    stem: str,
    gold_markdown_dir: Path,
    gold_docx_dir: Path,
    include_coverage: bool,
) -> tuple[list[str], list[str]]:
    """Copy markdown and docx files for one country and section.

    Returns relative paths under the run folder.
    """
    markdown_rels: list[str] = []
    docx_rels: list[str] = []
    pairs = [
        (gold_markdown_dir / f"{country}_{stem}.md", f"markdown/{country}_{stem}.md"),
        (
            gold_docx_dir / f"{country}_{stem}_with_notes.docx",
            f"docx/{country}_{stem}_with_notes.docx",
        ),
        (
            gold_docx_dir / f"{country}_{stem}_without_notes.docx",
            f"docx/{country}_{stem}_without_notes.docx",
        ),
    ]
    if include_coverage:
        pairs.extend(
            [
                (
                    gold_markdown_dir / f"{country}_{stem}_coverage.md",
                    f"markdown/{country}_{stem}_coverage.md",
                ),
                (
                    gold_docx_dir / f"{country}_{stem}_coverage.docx",
                    f"docx/{country}_{stem}_coverage.docx",
                ),
            ]
        )
    for src, rel in pairs:
        if not src.is_file():
            raise FileNotFoundError(f"Publish output not found: {src}")
        _copy_file(src, dest / rel)
        if rel.startswith("markdown/"):
            markdown_rels.append(rel)
        else:
            docx_rels.append(rel)
    return markdown_rels, docx_rels


def _write_section_yaml(
    dest: Path,
    record: Mapping[str, Any],
    stem: str,
) -> str:
    """Write the section YAML from embedded run-record text.

    Returns the relative path under the snapshot folder.
    """
    block = record.get("section_yaml")
    if not isinstance(block, dict):
        raise ValueError("section_yaml must be a mapping with path and text")
    text = block.get("text")
    if not isinstance(text, str) or not text:
        raise ValueError("section_yaml.text must be a non-empty string")
    raw_path = block.get("path") or f"{stem}.yml"
    if not isinstance(raw_path, str) or not raw_path:
        raise ValueError("section_yaml.path must be a non-empty string")
    name = Path(raw_path).name
    rel = f"specs/{name}"
    _write_text(dest / rel, text)
    return rel


def _write_embedded_prompts(
    dest: Path,
    record: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Write prompt files from the text stored in one run record.

    Returns manifest entries for those prompts.
    """
    prompts = record.get("prompts")
    if not isinstance(prompts, dict):
        raise ValueError("prompts must be a mapping")
    entries: list[dict[str, Any]] = []
    for stage in sorted(prompts):
        item = prompts[stage]
        if not isinstance(item, dict):
            raise ValueError(f"prompts[{stage!r}] must be a mapping")
        prompt_id = _required_str(item, "prompt_id")
        file_rel = _required_str(item, "file")
        stage_text = item.get("stage_text")
        if not isinstance(stage_text, str) or not stage_text:
            raise FileNotFoundError(
                f"Prompt text not found for stage {stage!r} ({prompt_id})"
            )
        snapshot_file = f"prompts/{_safe_prompt_rel(file_rel).as_posix()}"
        _write_text(dest / snapshot_file, stage_text)
        component_rels: list[str] = []
        for component in item.get("components") or []:
            if not isinstance(component, dict):
                raise ValueError(f"prompts[{stage!r}].components must be mappings")
            comp_path = _required_str(component, "path")
            comp_text = component.get("text")
            if not isinstance(comp_text, str):
                raise FileNotFoundError(
                    f"Prompt component text not found: {comp_path}"
                )
            snapshot_comp = f"prompts/{_safe_prompt_rel(comp_path).as_posix()}"
            _write_text(dest / snapshot_comp, comp_text)
            component_rels.append(snapshot_comp)
        fingerprint = item.get("fingerprint") or ""
        if not isinstance(fingerprint, str):
            fingerprint = ""
        status = item.get("status") or "active"
        if not isinstance(status, str):
            status = "active"
        entries.append(
            {
                "stage": stage,
                "prompt_id": prompt_id,
                "file": snapshot_file,
                "fingerprint": fingerprint,
                "status": status,
                "components": component_rels,
            }
        )
    return entries


def _write_generated_registry(
    dest: Path,
    prompts: Mapping[str, Mapping[str, Any]],
) -> None:
    """Write a registry.yml built from the embedded prompt records."""
    body = {"prompts": dict(prompts)}
    text = "# prompt registry\n" + yaml.safe_dump(body, sort_keys=False)
    _write_text(dest / "prompts" / "registry.yml", text)


def _load_run_record(path: Path) -> dict[str, Any]:
    """Read one reporting run JSON object."""
    if not path.is_file():
        raise FileNotFoundError(
            f"Reporting run record not found: {path}. "
            "Run notebook 09 before saving a publish snapshot."
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Reporting run record must be a JSON object: {path}")
    return data


def _copy_file(src: Path, dest: Path) -> None:
    """Copy ``src`` to ``dest``. Leaves an existing identical file in place."""
    if dest.is_file():
        if dest.read_bytes() != src.read_bytes():
            raise ValueError(f"Snapshot path already has different bytes: {dest}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)


def _safe_prompt_rel(rel: str) -> Path:
    """Return a relative prompt path that stays under the prompts folder."""
    if not rel or Path(rel).is_absolute() or ".." in Path(rel).parts:
        raise ValueError(f"Prompt path is not relative to the prompts folder: {rel}")
    return Path(rel)


def _write_text(path: Path, text: str) -> None:
    """Write UTF-8 text, creating parent folders."""
    if path.is_file():
        existing = path.read_text(encoding="utf-8")
        if existing != text:
            raise ValueError(f"Snapshot path already has different bytes: {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _required_str(mapping: Mapping[str, Any], key: str) -> str:
    """Return one required string field."""
    value = mapping.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} must be a non-empty string")
    return value


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    """Write a JSON object with a trailing newline."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8")
