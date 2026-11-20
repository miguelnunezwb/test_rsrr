"""Tests for the timestamped Gold publish snapshot."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from rsrs.publishing.snapshot import save_publish_snapshot


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _build_repo(tmp_path: Path) -> dict[str, Path]:
    """Create a tiny repo with Gold files and one reporting run record."""
    yaml_text = "yaml_format_version: '3.0-nov2026'\nsection_id: '3.1'\n"
    yaml_path = tmp_path / "assets" / "specifications" / "sections" / "3_1.yml"
    _write(yaml_path, yaml_text)

    markdown = tmp_path / ".local_data" / "gold" / "markdown"
    docx = tmp_path / ".local_data" / "gold" / "docx"
    _write(markdown / "BF_3_1.md", "# Burkina Faso\n")
    _write(markdown / "BF_3_1_coverage.md", "# Coverage\n")
    docx.mkdir(parents=True, exist_ok=True)
    (docx / "BF_3_1_with_notes.docx").write_bytes(b"with-notes")
    (docx / "BF_3_1_without_notes.docx").write_bytes(b"without-notes")
    (docx / "BF_3_1_coverage.docx").write_bytes(b"coverage")

    prompt = {
        "prompt_id": "reporting.write",
        "file": "reporting/write_v001.md",
        "fingerprint": "abcd1234abcd1234",
        "status": "active",
        "stage_text": "write the section\n",
        "rendered": "write the section\nuse plain words\n",
        "components": [{"path": "shared/rules.md", "text": "use plain words\n"}],
    }
    run = {
        "yaml_format_version": "3.0-nov2026",
        "section_yaml": {
            "path": str(yaml_path),
            "text": yaml_text,
        },
        "prompts": {"write": prompt, "edit": prompt},
    }
    reporting = tmp_path / ".local_data" / "gold_artifacts" / "reporting"
    run_id = "rid1"
    run_path = reporting / run_id / "BF" / "3_1" / "run.json"
    _write(run_path, json.dumps(run))
    _write(
        reporting / "latest.json",
        json.dumps({"run_id": run_id, "path": f"reporting/{run_id}"}),
    )
    return {
        "markdown": markdown,
        "docx": docx,
        "yaml": yaml_path,
        "run": run_path,
        "reporting": reporting,
        "run_id": run_id,
    }


def _save(tmp_path: Path, paths: dict[str, Path], **overrides: object):
    stamp = datetime(2026, 10, 2, 6, 12, 0, tzinfo=timezone.utc)
    kwargs = {
        "repo_root": tmp_path,
        "countries": ["BF"],
        "section_stems": ["3_1"],
        "gold_markdown_dir": paths["markdown"],
        "gold_docx_dir": paths["docx"],
        "section_status": {("BF", "3_1"): "DONE"},
        "coverage_status": {("BF", "3_1"): "DONE"},
        "run_timestamp": stamp,
        "reporting_dir": paths["reporting"],
        "reporting_run_id": paths["run_id"],
    }
    kwargs.update(overrides)
    return save_publish_snapshot(**kwargs)  # type: ignore[arg-type]


def test_snapshot_copies_outputs_yaml_and_prompts(tmp_path: Path) -> None:
    paths = _build_repo(tmp_path)
    saved = _save(tmp_path, paths)
    assert saved is not None
    run_dir = saved.run_dir
    assert run_dir.name == "20261002T061200Z"
    assert saved.section_count == 1
    assert saved.prompt_count == 1

    assert (run_dir / "markdown" / "BF_3_1.md").read_text(encoding="utf-8") == (
        "# Burkina Faso\n"
    )
    assert (run_dir / "docx" / "BF_3_1_with_notes.docx").read_bytes() == b"with-notes"
    assert (run_dir / "specs" / "3_1.yml").read_text(encoding="utf-8").startswith(
        "yaml_format_version:"
    )
    registry_text = (run_dir / "prompts" / "registry.yml").read_text(encoding="utf-8")
    assert registry_text.startswith("# prompt registry")
    assert (run_dir / "prompts" / "reporting" / "write_v001.md").is_file()
    assert (run_dir / "prompts" / "shared" / "rules.md").read_text(encoding="utf-8") == (
        "use plain words\n"
    )

    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["run_timestamp"] == "20261002T061200Z"
    assert manifest["registry"] == "prompts/registry.yml"
    section = manifest["sections"][0]
    assert section["country"] == "BF"
    assert section["section_stem"] == "3_1"
    assert section["section_status"] == "DONE"
    assert section["coverage_status"] == "DONE"
    assert section["section_yaml"] == "specs/3_1.yml"
    assert section["yaml_format_version"] == "3.0-nov2026"
    assert section["markdown"] == [
        "markdown/BF_3_1.md",
        "markdown/BF_3_1_coverage.md",
    ]
    assert section["docx"] == [
        "docx/BF_3_1_with_notes.docx",
        "docx/BF_3_1_without_notes.docx",
        "docx/BF_3_1_coverage.docx",
    ]
    assert section["prompts"][0]["stage"] == "edit"
    assert section["prompts"][0]["prompt_id"] == "reporting.write"
    assert section["prompts"][0]["file"] == "prompts/reporting/write_v001.md"
    assert section["prompts"][0]["fingerprint"] == "abcd1234abcd1234"
    assert section["prompts"][0]["components"] == ["prompts/shared/rules.md"]
    assert (paths["docx"] / "BF_3_1_with_notes.docx").read_bytes() == b"with-notes"


def test_snapshot_writes_yaml_from_embedded_text_when_path_is_gone(
    tmp_path: Path,
) -> None:
    paths = _build_repo(tmp_path)
    record = json.loads(paths["run"].read_text(encoding="utf-8"))
    record["section_yaml"]["path"] = "/other/machine/3_1.yml"
    paths["run"].write_text(json.dumps(record), encoding="utf-8")

    saved = _save(tmp_path, paths)
    assert saved is not None
    written = (saved.run_dir / "specs" / "3_1.yml").read_text(encoding="utf-8")
    assert written.startswith("yaml_format_version:")


def test_snapshot_skips_failed_sections_and_omits_missing_coverage(
    tmp_path: Path,
) -> None:
    paths = _build_repo(tmp_path)
    saved = _save(
        tmp_path,
        paths,
        countries=["BF", "ML"],
        section_status={("BF", "3_1"): "SKIPPED", ("ML", "3_1"): "MISSING_INPUT"},
        coverage_status={("BF", "3_1"): "MISSING_COVERAGE_INPUT"},
    )
    assert saved is not None
    assert saved.section_count == 1
    manifest = json.loads((saved.run_dir / "manifest.json").read_text(encoding="utf-8"))
    section = manifest["sections"][0]
    assert section["section_status"] == "SKIPPED"
    assert section["markdown"] == ["markdown/BF_3_1.md"]
    assert "markdown/BF_3_1_coverage.md" not in section["markdown"]
    assert not (saved.run_dir / "markdown" / "BF_3_1_coverage.md").exists()


def test_snapshot_returns_none_when_nothing_succeeded(tmp_path: Path) -> None:
    paths = _build_repo(tmp_path)
    saved = _save(
        tmp_path,
        paths,
        section_status={("BF", "3_1"): "VALIDATION_FAIL"},
    )
    assert saved is None
    assert not (tmp_path / ".local_data" / "runs").exists()


def test_snapshot_removes_partial_folder_when_prompt_text_is_missing(
    tmp_path: Path,
) -> None:
    paths = _build_repo(tmp_path)
    record = json.loads(paths["run"].read_text(encoding="utf-8"))
    record["prompts"]["write"]["stage_text"] = ""
    paths["run"].write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(FileNotFoundError, match="Prompt text not found"):
        _save(tmp_path, paths)
    assert not (tmp_path / ".local_data" / "runs" / "20261002T061200Z").exists()


def test_snapshot_rejects_a_prompt_path_that_leaves_the_prompts_folder(
    tmp_path: Path,
) -> None:
    paths = _build_repo(tmp_path)
    record = json.loads(paths["run"].read_text(encoding="utf-8"))
    record["prompts"]["write"]["components"] = [
        {"path": "../secret.md", "text": "nope"}
    ]
    paths["run"].write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ValueError, match="not relative"):
        _save(tmp_path, paths)


def test_snapshot_adds_a_suffix_when_the_timestamp_folder_exists(
    tmp_path: Path,
) -> None:
    paths = _build_repo(tmp_path)
    first = _save(tmp_path, paths)
    second = _save(tmp_path, paths)
    assert first is not None and second is not None
    assert first.run_dir.name == "20261002T061200Z"
    assert second.run_dir.name == "20261002T061200Z_2"
