"""Paths and JSON records for notebook 09 reporting runs.

A run folder holds one notebook execution. Stage files and a run record
sit under ``gold_artifacts/reporting/{run_id}/{country}/{section}/``.
On Databricks Runtime the root is the Unity Catalog volume. Locally the
root is ``.local_data/gold_artifacts``. This module does not use Spark.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping

from rsrs.prompting.loader import LoadedPrompt

DEFAULT_CATALOG = "prd_datascience_gfdrrsirshirs"
DEFAULT_SCHEMA = "sirs"
DEFAULT_GOLD_VOLUME = "gold_artifacts"

STAGE_ARTIFACT_VERSION = "3.0-nov2026"
RUN_ARTIFACT_VERSION = "1.1"

STAGE_FILES: dict[str, str] = {
    "extraction": "extraction.json",
    "citation_registry": "citation_registry.json",
    "actor_registry": "actor_registry.json",
    "coverage": "coverage.json",
    "table": "table.json",
    "write": "write.json",
    "edit": "edit.json",
    "run": "run.json",
}

PROMPT_STAGES: tuple[str, ...] = (
    "extract",
    "coverage",
    "table",
    "write",
    "edit",
)

LATEST_NAME = "latest.json"
MANIFEST_NAME = "manifest.json"


def on_databricks_runtime() -> bool:
    """Return True when this process runs on a Databricks cluster."""
    return bool(os.environ.get("DATABRICKS_RUNTIME_VERSION"))


def gold_artifacts_root(
    repo_root: Path,
    *,
    catalog: str = DEFAULT_CATALOG,
    schema: str = DEFAULT_SCHEMA,
    volume: str = DEFAULT_GOLD_VOLUME,
    on_databricks: bool | None = None,
) -> Path:
    """Return the gold artifacts root folder.

    Takes the repo root. On Databricks Runtime the root is the Unity Catalog
    volume. Locally the root is ``.local_data/gold_artifacts`` under the repo.
    Pass ``on_databricks`` to override the environment check.
    Returns a Path. This function writes no files.
    """
    if on_databricks if on_databricks is not None else on_databricks_runtime():
        return Path(f"/Volumes/{catalog}/{schema}/{volume}")
    return Path(repo_root) / ".local_data" / "gold_artifacts"


def reporting_root(
    repo_root: Path,
    *,
    catalog: str = DEFAULT_CATALOG,
    schema: str = DEFAULT_SCHEMA,
    volume: str = DEFAULT_GOLD_VOLUME,
    on_databricks: bool | None = None,
) -> Path:
    """Return the reporting JSON root under gold artifacts.

    Takes the same arguments as :func:`gold_artifacts_root`.
    Returns ``{gold_artifacts}/reporting``. This function writes no files.
    """
    return gold_artifacts_root(
        repo_root,
        catalog=catalog,
        schema=schema,
        volume=volume,
        on_databricks=on_databricks,
    ) / "reporting"


def retrieval_dir(
    repo_root: Path,
    *,
    catalog: str = DEFAULT_CATALOG,
    schema: str = DEFAULT_SCHEMA,
    volume: str = DEFAULT_GOLD_VOLUME,
    on_databricks: bool | None = None,
) -> Path:
    """Return the notebook 08 retrieval JSON folder.

    On Databricks Runtime this is ``{volume}/silver/retrieval``.
    Locally this is ``.local_data/silver/retrieval``.
    Returns a Path. This function writes no files.
    """
    if on_databricks if on_databricks is not None else on_databricks_runtime():
        return (
            gold_artifacts_root(
                repo_root,
                catalog=catalog,
                schema=schema,
                volume=volume,
                on_databricks=True,
            )
            / "silver"
            / "retrieval"
        )
    return Path(repo_root) / ".local_data" / "silver" / "retrieval"


def run_stamp(moment: datetime | None = None) -> str:
    """Return a UTC folder name such as ``20261120T025800Z``.

    Takes an optional datetime. Uses the current UTC time when omitted.
    Returns the stamp string. This function writes no files.
    """
    value = moment or datetime.now(timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)
    return value.strftime("%Y%m%dT%H%M%SZ")


def unique_run_id(
    reporting_dir: Path,
    moment: datetime | None = None,
) -> str:
    """Return a run id whose folder does not already exist.

    Takes the reporting root and an optional datetime.
    Appends ``_2``, ``_3``, and so on when the stamp folder exists.
    Returns the run id string. This function writes no files.
    """
    stamp = run_stamp(moment)
    candidate = reporting_dir / stamp
    if not candidate.exists():
        return stamp
    number = 2
    while (reporting_dir / f"{stamp}_{number}").exists():
        number += 1
    return f"{stamp}_{number}"


def run_dir(reporting_dir: Path, run_id: str) -> Path:
    """Return ``{reporting_dir}/{run_id}``."""
    return reporting_dir / run_id


def section_dir(
    reporting_dir: Path,
    run_id: str,
    country: str,
    section_fs: str,
) -> Path:
    """Return the folder for one country and section in a run.

    Takes the reporting root, run id, country code, and section stem such as
    ``3_1``. Returns that Path. This function writes no files.
    """
    return run_dir(reporting_dir, run_id) / country / section_fs


def stage_path(
    reporting_dir: Path,
    run_id: str,
    country: str,
    section_fs: str,
    stage: str,
) -> Path:
    """Return the JSON path for one stage in a section folder.

    Takes the reporting root, run id, country, section stem, and a stage key
    from :data:`STAGE_FILES`. Returns the file Path.
    Raises ``KeyError`` when the stage key is unknown.
    """
    filename = STAGE_FILES[stage]
    return section_dir(reporting_dir, run_id, country, section_fs) / filename


def stage_metadata(
    *,
    run_id: str,
    prompt_id: str | None = None,
    prompt_file: str | None = None,
    prompt_fingerprint: str | None = None,
) -> dict[str, str]:
    """Return metadata fields to add to a stage JSON object.

    Takes the run id. Prompt fields are optional. Citation and actor files
    omit them. Returns a dict with ``run_id`` and any prompt fields that
    were passed. This function writes no files.
    """
    out: dict[str, str] = {"run_id": run_id}
    if prompt_id is not None:
        out["prompt_id"] = prompt_id
    if prompt_file is not None:
        out["prompt_file"] = prompt_file
    if prompt_fingerprint is not None:
        out["prompt_fingerprint"] = prompt_fingerprint
    return out


def prompt_record(loaded: LoadedPrompt) -> dict[str, Any]:
    """Return the run-record prompt object for one loaded prompt.

    Takes a :class:`LoadedPrompt`. Returns prompt id, file path, fingerprint,
    stage text, rendered text, and component path/text pairs.
    This function writes no files.
    """
    components = [
        {"path": path, "text": text}
        for path, text in zip(loaded.entry.components, loaded.component_texts)
    ]
    return {
        "prompt_id": loaded.prompt_id,
        "file": loaded.entry.file,
        "fingerprint": loaded.fingerprint,
        "status": loaded.entry.status,
        "stage_text": loaded.stage_text,
        "rendered": loaded.rendered,
        "components": components,
    }


def build_run_record(
    *,
    run_id: str,
    run_timestamp: str,
    country: str,
    country_name: str,
    section_id: str,
    yaml_format_version: str,
    section_yaml_path: str,
    section_yaml_text: str,
    prompts: Mapping[str, Mapping[str, Any]],
    enabled_stages: list[str],
    skipped_stages: list[str],
    input_paths: Mapping[str, str],
    output_paths: Mapping[str, str],
    stage_models: Mapping[str, Any],
    dry_run: bool,
    use_graph_facts: bool,
    graph_fact_counts_by_sub_section: Mapping[str, Any],
    validation_results: Mapping[str, Any],
    knowledge_graph: Mapping[str, Any],
    source_run_id: str | None = None,
    copied_stages: list[str] | None = None,
    no_documents_for_step: bool = False,
) -> dict[str, Any]:
    """Return one fat run JSON object.

    Takes run identity, country and section fields, the full section YAML,
    and prompt snapshots from :func:`prompt_record`. Also takes stage flags,
    models, and validation results.
    ``knowledge_graph`` is the snapshot from
    :meth:`rsrs.platform.knowledge_graph.KnowledgeGraphPolicy.as_record`.
    ``source_run_id`` names the earlier run when stages were copied.
    Returns the mapping that notebook 09 writes to ``run.json``.
    This function writes no files.
    """
    record: dict[str, Any] = {
        "artifact_version": RUN_ARTIFACT_VERSION,
        "run_id": run_id,
        "run_timestamp": run_timestamp,
        "country": country,
        "country_name": country_name,
        "section_id": section_id,
        "yaml_format_version": yaml_format_version,
        "section_yaml": {
            "path": section_yaml_path,
            "text": section_yaml_text,
        },
        "prompts": dict(prompts),
        "enabled_stages": list(enabled_stages),
        "skipped_stages": list(skipped_stages),
        "source_run_id": source_run_id,
        "copied_stages": list(copied_stages or []),
        "input_paths": dict(input_paths),
        "output_paths": dict(output_paths),
        "stage_models": dict(stage_models),
        "dry_run": dry_run,
        "use_graph_facts": use_graph_facts,
        "knowledge_graph": dict(knowledge_graph),
        "graph_fact_counts_by_sub_section": dict(graph_fact_counts_by_sub_section),
        "validation_results": dict(validation_results),
        "no_documents_for_step": no_documents_for_step,
    }
    return record


def write_json(path: Path, obj: Mapping[str, Any]) -> None:
    """Write a JSON object through a temp file in the same folder.

    Takes the destination path and a mapping. Creates parent folders.
    Replaces the destination when the write finishes.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_fd, tmp_path = tempfile.mkstemp(dir=path.parent, prefix=".tmp_", suffix=".json")
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as handle:
            json.dump(obj, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        shutil.move(tmp_path, str(path))
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def read_json(path: Path) -> dict[str, Any]:
    """Read one JSON object from disk.

    Takes a file path. Returns the mapping.
    Raises ``FileNotFoundError`` when the file is missing.
    Raises ``ValueError`` when the file is not a JSON object.
    """
    if not path.is_file():
        raise FileNotFoundError(f"JSON file not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"JSON file must be an object: {path}")
    return data


def read_latest(reporting_dir: Path) -> dict[str, Any] | None:
    """Return the latest pointer object, or None when it is missing.

    Takes the reporting root. Reads ``latest.json``.
    Returns the mapping, or None when the file does not exist.
    Raises ``ValueError`` when the file is not a JSON object.
    """
    path = reporting_dir / LATEST_NAME
    if not path.is_file():
        return None
    return read_json(path)


def write_latest(
    reporting_dir: Path,
    run_id: str,
    *,
    written_at: str | None = None,
) -> dict[str, Any]:
    """Write ``latest.json`` so readers can find the newest run.

    Takes the reporting root and the finished run id.
    Returns the pointer mapping that was written.
    """
    payload = {
        "run_id": run_id,
        "path": f"reporting/{run_id}",
        "written_at": written_at or datetime.now(timezone.utc).isoformat(),
    }
    write_json(reporting_dir / LATEST_NAME, payload)
    return payload


def resolve_run_id(
    reporting_dir: Path,
    run_id: str | None = None,
) -> str:
    """Return an explicit run id, or the id stored in ``latest.json``.

    Takes the reporting root and an optional run id.
    Returns the run id string.
    Raises ``FileNotFoundError`` when no id is given and latest is missing.
    Raises ``ValueError`` when latest has no run id.
    """
    if run_id:
        return run_id
    latest = read_latest(reporting_dir)
    if latest is None:
        raise FileNotFoundError(
            f"No reporting latest.json at {reporting_dir / LATEST_NAME}"
        )
    value = latest.get("run_id")
    if not isinstance(value, str) or not value:
        raise ValueError(f"latest.json is missing run_id: {reporting_dir / LATEST_NAME}")
    return value


def iter_volume_files(files: Any, directory: str) -> Iterator[str]:
    """Yield every file path under a Unity Catalog volume folder.

    Takes a Databricks Files API client and a volume directory path.
    Walks subfolders. Returns file paths only. This function writes no files.
    """
    for entry in files.list_directory_contents(directory):
        if entry.is_directory:
            yield from iter_volume_files(files, entry.path)
        else:
            yield entry.path


def download_volume_file(files: Any, volume_path: str, local_path: Path) -> int:
    """Copy one volume file onto the local disk.

    Takes a Databricks Files API client, the volume path, and the dest path.
    Returns the number of bytes written.
    """
    raw = files.download(volume_path)
    stream = getattr(raw, "contents", raw)
    data = stream.read() if hasattr(stream, "read") else stream
    if isinstance(data, str):
        data = data.encode("utf-8")
    dest = Path(local_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return len(data)


def sync_reporting_run_from_volume(
    files: Any,
    dest_root: Path,
    *,
    volume_reporting: str | None = None,
    run_id: str | None = None,
) -> str:
    """Copy ``latest.json`` and one reporting run from the volume.

    Takes a Databricks Files API client and the local reporting root.
    Uses volume ``latest.json`` when ``run_id`` is omitted.
    Returns the run id that was copied.
    """
    volume_root = (
        volume_reporting or str(reporting_root(Path("."), on_databricks=True))
    ).rstrip("/")
    dest = Path(dest_root)
    latest_volume = f"{volume_root}/{LATEST_NAME}"
    try:
        download_volume_file(files, latest_volume, dest / LATEST_NAME)
    except Exception:
        if not run_id:
            raise FileNotFoundError(
                f"No reporting latest.json at {latest_volume}. "
                "Run notebook 09 first."
            ) from None
    resolved = resolve_run_id(dest, run_id)
    run_volume = f"{volume_root}/{resolved}"
    n_files = 0
    try:
        for volume_path in iter_volume_files(files, run_volume):
            rel = volume_path[len(run_volume) + 1 :]
            download_volume_file(files, volume_path, dest / resolved / rel)
            n_files += 1
    except Exception as exc:
        raise FileNotFoundError(
            f"No reporting run at {run_volume}. Run notebook 09 first."
        ) from exc
    if n_files == 0:
        raise FileNotFoundError(
            f"No reporting files under {run_volume}. Run notebook 09 first."
        )
    return resolved


def resolve_section_dir(
    reporting_dir: Path,
    country: str,
    section_fs: str,
    run_id: str | None = None,
) -> Path:
    """Return the section folder for latest, or for an explicit run id.

    Takes the reporting root, country code, and section stem.
    Returns that Path. This function writes no files.
    """
    resolved = resolve_run_id(reporting_dir, run_id)
    return section_dir(reporting_dir, resolved, country, section_fs)


def existing_stage_source(
    dest_path: Path,
    latest_path: Path | None,
    *,
    enabled: bool,
    overwrite: bool,
) -> Path | None:
    """Return a JSON path to copy, or None when the stage should run.

    Takes the path in the current run folder and the matching path in the
    latest run, if any. A disabled stage, or ``overwrite=False`` when a
    prior file exists, returns that prior path.
    Returns None when the notebook should generate a new artifact.
    Raises ``FileNotFoundError`` when a copy is required and no file exists.
    """
    if dest_path.is_file() and not overwrite:
        return dest_path
    if not enabled:
        if dest_path.is_file():
            return dest_path
        if latest_path is not None and latest_path.is_file():
            return latest_path
        raise FileNotFoundError(
            f"Stage is disabled but no artifact exists at {dest_path}"
            + (f" or {latest_path}" if latest_path is not None else "")
        )
    if not overwrite and latest_path is not None and latest_path.is_file():
        return latest_path
    return None


def write_run_manifest(reporting_dir: Path, run_id: str) -> dict[str, Any]:
    """Write ``manifest.json`` listing country and section files in a run.

    Takes the reporting root and run id. Scans the run folder.
    Returns the manifest mapping that was written.
    """
    dest = run_dir(reporting_dir, run_id)
    dest.mkdir(parents=True, exist_ok=True)
    sections: list[dict[str, Any]] = []
    countries: list[dict[str, Any]] = []
    if dest.is_dir():
        for country_path in sorted(p for p in dest.iterdir() if p.is_dir()):
            country_files = sorted(
                p.name for p in country_path.iterdir() if p.is_file()
            )
            if country_files:
                countries.append(
                    {
                        "country": country_path.name,
                        "files": country_files,
                    }
                )
            for section_path in sorted(
                p for p in country_path.iterdir() if p.is_dir()
            ):
                files = sorted(
                    p.name for p in section_path.iterdir() if p.is_file()
                )
                sections.append(
                    {
                        "country": country_path.name,
                        "section_fs": section_path.name,
                        "files": files,
                    }
                )
    payload = {
        "run_id": run_id,
        "countries": countries,
        "sections": sections,
    }
    write_json(dest / MANIFEST_NAME, payload)
    return payload
