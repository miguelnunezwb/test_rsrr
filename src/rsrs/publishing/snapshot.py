"""Save a timestamped copy of a publish run.

Copies Gold markdown, Gold Word files, section YAML, and prompt files
into ``.local_data/runs/{timestamp}/``. Writes ``manifest.json`` with
the prompt ids, file paths, and fingerprints from notebook 09.
The latest Gold files stay in ``.local_data/gold/``.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from rsrs.platform.runtime import prompts_dir, specifications_dir
from rsrs.prompting.registry import load_registry

_SUCCESS = {"DONE", "SKIPPED"}
RUNS_RELATIVE = Path(".local_data") / "runs"
SILVER_RUNS_RELATIVE = Path(".local_data") / "silver" / "runs"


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
) -> PublishSnapshot | None:
    """Copy successful Gold outputs and the prompts that produced them.

    Takes the repo root, enabled countries, and Gold filename stems such as
    ``2_1``. Takes the Gold markdown and docx directories. Takes status maps
    keyed by ``(country, section_stem)``. Status ``DONE`` or ``SKIPPED`` is
    copied. Other statuses are left out.
    Takes an optional UTC timestamp. When omitted, uses the current UTC time.
    The silver run record ``.local_data/silver/runs/{country}_{stem}_run.json``
    names the section YAML, prompt ids, and fingerprints.
    Returns a :class:`PublishSnapshot`. Returns ``None`` when no section
    succeeded.
    Raises ``FileNotFoundError`` when a successful section is missing a Gold
    file or its silver run record. Also raises ``FileNotFoundError`` when the
    section YAML or a prompt file is missing.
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
) -> dict[str, Any]:
    """Copy files into ``dest`` and write ``manifest.json``.

    Returns the manifest mapping that was written.
    """
    prompts_root = prompts_dir(repo_root)
    registry = load_registry(repo_root)
    _copy_file(prompts_root / "registry.yml", dest / "prompts" / "registry.yml")

    sections: list[dict[str, Any]] = []
    for country, stem in selected:
        record_path = repo_root / SILVER_RUNS_RELATIVE / f"{country}_{stem}_run.json"
        record = _load_run_record(record_path)
        yaml_path = _resolve_section_yaml(
            _required_str(
                _required_mapping(record.get("input_paths"), "input_paths"),
                "section_yaml",
            ),
            repo_root,
        )
        _copy_file(yaml_path, dest / "specs" / yaml_path.name)

        cov_status = coverage_status.get((country, stem), "NOT_RUN")
        markdown_rels, docx_rels = _copy_outputs(
            dest=dest,
            country=country,
            stem=stem,
            gold_markdown_dir=gold_markdown_dir,
            gold_docx_dir=gold_docx_dir,
            include_coverage=cov_status in _SUCCESS,
        )
        prompts = _copy_prompts(
            dest=dest,
            prompts_root=prompts_root,
            registry=registry,
            record=record,
        )
        spec_version = record.get("spec_version", "")
        sections.append(
            {
                "country": country,
                "section_stem": stem,
                "section_status": section_status.get((country, stem), "NOT_RUN"),
                "coverage_status": cov_status,
                "section_yaml": f"specs/{yaml_path.name}",
                "spec_version": spec_version if isinstance(spec_version, str) else "",
                "markdown": markdown_rels,
                "docx": docx_rels,
                "prompts": prompts,
            }
        )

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


def _copy_prompts(
    *,
    dest: Path,
    prompts_root: Path,
    registry: Mapping[str, Any],
    record: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Copy prompt files named by one silver run record.

    Returns manifest entries for those prompts.
    """
    prompt_ids = _string_map(record.get("prompt_files"), "prompt_files")
    fingerprints = _string_map(
        record.get("prompt_fingerprints") or {},
        "prompt_fingerprints",
    )
    run_components = _component_map(record.get("components") or {})
    entries: list[dict[str, Any]] = []
    for stage in sorted(prompt_ids):
        prompt_id = prompt_ids[stage]
        if prompt_id not in registry:
            raise KeyError(f"Unknown prompt id in silver run record: {prompt_id!r}")
        entry = registry[prompt_id]
        rels = [entry.file, *entry.components]
        for rel in run_components.get(stage, []):
            if rel not in rels:
                rels.append(rel)
        copied: list[str] = []
        for rel in rels:
            src = _prompt_file(prompts_root, rel)
            snapshot_rel = f"prompts/{Path(rel).as_posix()}"
            _copy_file(src, dest / snapshot_rel)
            copied.append(snapshot_rel)
        entries.append(
            {
                "stage": stage,
                "prompt_id": prompt_id,
                "file": copied[0],
                "fingerprint": fingerprints.get(stage, ""),
                "components": copied[1:],
            }
        )
    return entries


def _resolve_section_yaml(raw: str, repo_root: Path) -> Path:
    """Return the section YAML file named by a silver run record.

    Uses the stored path when that file still exists. Otherwise uses the
    file name under ``assets/specifications/sections/``.
    """
    path = Path(raw)
    if not path.is_absolute():
        path = repo_root / path
    if path.is_file():
        return path
    fallback = specifications_dir(repo_root) / "sections" / Path(raw).name
    if fallback.is_file():
        return fallback
    raise FileNotFoundError(f"Section YAML not found: {raw}")


def _load_run_record(path: Path) -> dict[str, Any]:
    """Read one silver run JSON object."""
    if not path.is_file():
        raise FileNotFoundError(
            f"Silver run record not found: {path}. "
            "Run notebook 09 before saving a publish snapshot."
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Silver run record must be a JSON object: {path}")
    return data


def _copy_file(src: Path, dest: Path) -> None:
    """Copy ``src`` to ``dest``. Leaves an existing identical file in place."""
    if dest.is_file():
        if dest.read_bytes() != src.read_bytes():
            raise ValueError(f"Snapshot path already has different bytes: {dest}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)


def _prompt_file(prompts_root: Path, rel: str) -> Path:
    """Return a prompt file path that stays inside the prompts folder."""
    if not rel or Path(rel).is_absolute() or ".." in Path(rel).parts:
        raise ValueError(f"Prompt path is not relative to the prompts folder: {rel}")
    path = (prompts_root / rel).resolve()
    root = prompts_root.resolve()
    if path != root and root not in path.parents:
        raise ValueError(f"Prompt path is not relative to the prompts folder: {rel}")
    if not path.is_file():
        raise FileNotFoundError(f"Prompt file not found: {path}")
    return path


def _required_mapping(value: Any, label: str) -> Mapping[str, Any]:
    """Return ``value`` when it is a mapping."""
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a mapping")
    return value


def _required_str(mapping: Mapping[str, Any], key: str) -> str:
    """Return one required string field."""
    value = mapping.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} must be a non-empty string")
    return value


def _string_map(value: Any, label: str) -> dict[str, str]:
    """Return a mapping of strings to strings."""
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a mapping")
    out: dict[str, str] = {}
    for key, item in value.items():
        if not isinstance(key, str) or not isinstance(item, str):
            raise ValueError(f"{label} must map strings to strings")
        out[key] = item
    return out


def _component_map(value: Any) -> dict[str, list[str]]:
    """Return a mapping of stage name to component paths."""
    if not isinstance(value, dict):
        raise ValueError("components must be a mapping")
    out: dict[str, list[str]] = {}
    for key, item in value.items():
        if not isinstance(key, str):
            raise ValueError("components keys must be strings")
        if not isinstance(item, list) or not all(isinstance(part, str) for part in item):
            raise ValueError(f"components[{key!r}] must be a list of strings")
        out[key] = list(item)
    return out


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    """Write a JSON object with a trailing newline."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8")
