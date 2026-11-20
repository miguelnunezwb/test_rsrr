"""Tests for reporting run folder paths and fat run records."""

from __future__ import annotations

import io
from datetime import datetime, timezone
from pathlib import Path

import pytest

from rsrs.prompting.loader import LoadedPrompt
from rsrs.prompting.registry import PromptEntry
from rsrs.reporting.artifacts import (
    RUN_ARTIFACT_VERSION,
    STAGE_ARTIFACT_VERSION,
    build_run_record,
    existing_stage_source,
    gold_artifacts_root,
    prompt_record,
    read_latest,
    reporting_root,
    resolve_run_id,
    resolve_section_dir,
    sync_reporting_run_from_volume,
    retrieval_dir,
    section_dir,
    stage_metadata,
    stage_path,
    unique_run_id,
    write_json,
    write_latest,
    write_run_manifest,
)


def test_gold_artifacts_root_local_and_volume(tmp_path: Path) -> None:
    local = gold_artifacts_root(tmp_path, on_databricks=False)
    assert local == tmp_path / ".local_data" / "gold_artifacts"
    volume = gold_artifacts_root(tmp_path, on_databricks=True)
    assert volume == Path(
        "/Volumes/prd_datascience_gfdrrsirshirs/sirs/gold_artifacts"
    )


def test_reporting_and_retrieval_dirs(tmp_path: Path) -> None:
    assert reporting_root(tmp_path, on_databricks=False) == (
        tmp_path / ".local_data" / "gold_artifacts" / "reporting"
    )
    assert retrieval_dir(tmp_path, on_databricks=False) == (
        tmp_path / ".local_data" / "silver" / "retrieval"
    )
    assert retrieval_dir(tmp_path, on_databricks=True) == Path(
        "/Volumes/prd_datascience_gfdrrsirshirs/sirs/gold_artifacts"
        "/silver/retrieval"
    )


def test_unique_run_id_adds_suffix_when_folder_exists(tmp_path: Path) -> None:
    reporting = tmp_path / "reporting"
    stamp = datetime(2026, 11, 20, 2, 58, 0, tzinfo=timezone.utc)
    first = unique_run_id(reporting, stamp)
    assert first == "20261120T025800Z"
    (reporting / first).mkdir(parents=True)
    second = unique_run_id(reporting, stamp)
    assert second == "20261120T025800Z_2"


def test_stage_path_and_metadata() -> None:
    root = Path("/tmp/reporting")
    path = stage_path(root, "rid", "GN", "3_1", "edit")
    assert path == root / "rid" / "GN" / "3_1" / "edit.json"
    meta = stage_metadata(
        run_id="rid",
        prompt_id="reporting.edit",
        prompt_file="reporting/editing/edit_v002.md",
        prompt_fingerprint="abcd",
    )
    assert meta["run_id"] == "rid"
    assert meta["prompt_id"] == "reporting.edit"
    actor_meta = stage_metadata(run_id="rid")
    assert actor_meta == {"run_id": "rid"}
    assert STAGE_ARTIFACT_VERSION == "3.0-nov2026"


def test_prompt_record_embeds_full_text() -> None:
    loaded = LoadedPrompt(
        prompt_id="reporting.write",
        entry=PromptEntry(
            prompt_id="reporting.write",
            file="reporting/writing/write_v004.md",
            components=("shared/narrative_rules.md",),
            status="active",
            description="write",
        ),
        stage_text="write the section",
        component_texts=("use plain words",),
        rendered="write the section\nuse plain words",
        fingerprint="fp16charshex0000",
    )
    record = prompt_record(loaded)
    assert record["prompt_id"] == "reporting.write"
    assert record["file"] == "reporting/writing/write_v004.md"
    assert record["stage_text"] == "write the section"
    assert record["rendered"] == "write the section\nuse plain words"
    assert record["components"] == [
        {"path": "shared/narrative_rules.md", "text": "use plain words"}
    ]


def test_build_run_record_embeds_yaml_and_prompts() -> None:
    prompts = {
        "write": {
            "prompt_id": "reporting.write",
            "file": "reporting/writing/write_v004.md",
            "fingerprint": "fp",
            "status": "active",
            "stage_text": "write",
            "rendered": "write rendered",
            "components": [],
        }
    }
    record = build_run_record(
        run_id="rid",
        run_timestamp="2026-11-20T02:58:00+00:00",
        country="GN",
        country_name="Guinea",
        section_id="3.1",
        yaml_format_version="3.0-nov2026",
        section_yaml_path="assets/specifications/sections/3_1.yml",
        section_yaml_text="section_id: '3.1'\n",
        prompts=prompts,
        enabled_stages=["write"],
        skipped_stages=["extract"],
        input_paths={"retrieval": "x.json"},
        output_paths={"write": "write.json"},
        stage_models={"write": {"model": "m"}},
        dry_run=False,
        use_graph_facts=False,
        graph_fact_counts_by_sub_section={},
        validation_results={"write": True},
        knowledge_graph={
            "mode": "identity",
            "actor_matching": True,
            "graph_expansion": False,
            "confirmed_parent": False,
            "likely_parent_mode": "off",
            "use_graph_facts": False,
        },
        source_run_id="old",
        copied_stages=["extract"],
    )
    assert record["artifact_version"] == RUN_ARTIFACT_VERSION
    assert record["section_yaml"]["text"] == "section_id: '3.1'\n"
    assert record["prompts"]["write"]["rendered"] == "write rendered"
    assert record["source_run_id"] == "old"
    assert record["copied_stages"] == ["extract"]
    assert record["knowledge_graph"]["mode"] == "identity"
    assert record["stage_models"] == {"write": {"model": "m"}}
    assert "sources" not in record["knowledge_graph"]
    assert record["no_documents_for_step"] is False


def test_latest_pointer_round_trip(tmp_path: Path) -> None:
    reporting = tmp_path / "reporting"
    assert read_latest(reporting) is None
    write_latest(reporting, "rid1", written_at="2026-11-20T02:58:00+00:00")
    latest = read_latest(reporting)
    assert latest is not None
    assert latest["run_id"] == "rid1"
    assert latest["path"] == "reporting/rid1"
    assert resolve_run_id(reporting) == "rid1"
    assert resolve_section_dir(reporting, "GN", "3_1") == (
        reporting / "rid1" / "GN" / "3_1"
    )


def test_resolve_run_id_prefers_explicit_value(tmp_path: Path) -> None:
    reporting = tmp_path / "reporting"
    write_latest(reporting, "latest")
    assert resolve_run_id(reporting, "chosen") == "chosen"


def test_existing_stage_source_copy_and_generate(tmp_path: Path) -> None:
    dest = tmp_path / "new" / "edit.json"
    latest = tmp_path / "old" / "edit.json"
    latest.parent.mkdir(parents=True)
    latest.write_text("{}", encoding="utf-8")

    assert (
        existing_stage_source(dest, latest, enabled=True, overwrite=True) is None
    )
    assert existing_stage_source(
        dest, latest, enabled=True, overwrite=False
    ) == latest
    assert existing_stage_source(
        dest, latest, enabled=False, overwrite=True
    ) == latest

    dest.parent.mkdir(parents=True)
    dest.write_text("{}", encoding="utf-8")
    assert existing_stage_source(
        dest, latest, enabled=True, overwrite=False
    ) == dest


def test_existing_stage_source_raises_when_disabled_and_missing(
    tmp_path: Path,
) -> None:
    dest = tmp_path / "new" / "edit.json"
    with pytest.raises(FileNotFoundError, match="Stage is disabled"):
        existing_stage_source(
            dest, None, enabled=False, overwrite=True
        )


def test_write_run_manifest_lists_section_files(tmp_path: Path) -> None:
    reporting = tmp_path / "reporting"
    write_json(
        section_dir(reporting, "rid", "GN", "3_1") / "edit.json",
        {"ok": True},
    )
    manifest = write_run_manifest(reporting, "rid")
    assert manifest["run_id"] == "rid"
    assert manifest["sections"][0]["country"] == "GN"
    assert "edit.json" in manifest["sections"][0]["files"]


class _VolumeEntry:
    def __init__(self, path: str, is_directory: bool) -> None:
        self.path = path
        self.is_directory = is_directory


class _FakeVolumeFiles:
    def __init__(self, blobs: dict[str, bytes]) -> None:
        self.blobs = blobs

    def download(self, path: str) -> object:
        payload = self.blobs[path]

        class _Resp:
            def __init__(self, data: bytes) -> None:
                self.contents = io.BytesIO(data)

        return _Resp(payload)

    def list_directory_contents(self, directory: str):
        prefix = directory.rstrip("/") + "/"
        seen: set[str] = set()
        for path in self.blobs:
            if not path.startswith(prefix):
                continue
            rest = path[len(prefix) :]
            child = rest.split("/", 1)[0]
            child_path = prefix + child
            if child_path in seen:
                continue
            seen.add(child_path)
            yield _VolumeEntry(child_path, "/" in rest)


def test_sync_reporting_run_from_volume_copies_latest_run(tmp_path: Path) -> None:
    volume = "/Volumes/prd_datascience_gfdrrsirshirs/sirs/gold_artifacts/reporting"
    run_id = "20261120T114937Z"
    files = _FakeVolumeFiles(
        {
            f"{volume}/latest.json": (
                b'{"run_id": "20261120T114937Z", "path": "reporting/20261120T114937Z"}'
            ),
            f"{volume}/{run_id}/BJ/3_1/edit.json": b'{"country": "BJ"}',
            f"{volume}/{run_id}/ML/sources.json": b'{"country": "ML"}',
            f"{volume}/{run_id}/NE/5_2/run.json": b'{"country": "NE"}',
        }
    )
    dest = tmp_path / "reporting"
    copied = sync_reporting_run_from_volume(files, dest)
    assert copied == run_id
    assert (dest / "latest.json").is_file()
    assert (dest / run_id / "BJ" / "3_1" / "edit.json").read_text(
        encoding="utf-8"
    ) == '{"country": "BJ"}'
    assert (dest / run_id / "ML" / "sources.json").is_file()
    assert (dest / run_id / "NE" / "5_2" / "run.json").is_file()


def test_sync_reporting_run_from_volume_honors_run_id(tmp_path: Path) -> None:
    volume = "/Volumes/prd_datascience_gfdrrsirshirs/sirs/gold_artifacts/reporting"
    files = _FakeVolumeFiles(
        {
            f"{volume}/latest.json": b'{"run_id": "latest_run"}',
            f"{volume}/pinned_run/GN/3_1/edit.json": b'{"country": "GN"}',
        }
    )
    dest = tmp_path / "reporting"
    copied = sync_reporting_run_from_volume(files, dest, run_id="pinned_run")
    assert copied == "pinned_run"
    assert (dest / "pinned_run" / "GN" / "3_1" / "edit.json").is_file()
