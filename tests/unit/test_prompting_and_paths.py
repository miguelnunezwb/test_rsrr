"""Unit tests for repo root resolution and prompt loading."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from rsrs.platform.runtime import (
    find_repo_root,
    ontology_dir,
    section_spec_path,
)
from rsrs.prompting.fingerprints import fingerprint
from rsrs.prompting.loader import load_prompt
from rsrs.prompting.registry import load_registry
from rsrs.prompting.renderer import render_system_prompt


REPO_ROOT = Path(__file__).resolve().parents[2]

ACTIVE_IDS = [
    "document_metadata.extract",
    "document_metadata.date",
    "reporting.extract",
    "reporting.coverage",
    "reporting.table",
    "reporting.write",
    "reporting.edit",
    "reporting.editor_ai_edit",
    "reporting.editor_web_research",
    "reporting.editor_web_incorporate",
    "reporting.editor_table_ai_edit",
    "diagrams.extract",
    "diagrams.build",
]


def test_find_repo_root_from_repo_root(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABRICKS_PROJECT_ROOT", raising=False)
    assert find_repo_root(REPO_ROOT) == REPO_ROOT


def test_find_repo_root_from_nested_dir(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABRICKS_PROJECT_ROOT", raising=False)
    nested = REPO_ROOT / "notebooks" / "60_reporting"
    nested.mkdir(parents=True, exist_ok=True)
    assert find_repo_root(nested) == REPO_ROOT


def test_find_repo_root_without_setup_py(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Workspace upload keeps assets+src but removes the setup.py FILE."""
    monkeypatch.delenv("DATABRICKS_PROJECT_ROOT", raising=False)
    (tmp_path / "src" / "rsrs").mkdir(parents=True)
    reg = tmp_path / "assets" / "prompts"
    reg.mkdir(parents=True)
    (reg / "registry.yml").write_text("prompts: {}\n", encoding="utf-8")
    nested = tmp_path / "notebooks" / "20_ingestion"
    nested.mkdir(parents=True)
    assert find_repo_root(nested) == tmp_path


def test_active_registry_ids_resolve() -> None:
    registry = load_registry(REPO_ROOT)
    for prompt_id in ACTIVE_IDS:
        assert prompt_id in registry
        assert registry[prompt_id].status == "active"
        loaded = load_prompt(prompt_id, repo_root=REPO_ROOT)
        assert loaded.rendered
        assert len(loaded.fingerprint) == 16


def test_retired_ids_refused_by_default() -> None:
    with pytest.raises(PermissionError):
        load_prompt("reporting.extract.v001", repo_root=REPO_ROOT)
    with pytest.raises(PermissionError):
        load_prompt("reporting.actors", repo_root=REPO_ROOT)
    with pytest.raises(PermissionError):
        load_prompt("reporting.actors_hierarchy", repo_root=REPO_ROOT)


def test_retired_ids_load_with_override() -> None:
    loaded = load_prompt(
        "reporting.extract.v001",
        repo_root=REPO_ROOT,
        allow_retired=True,
    )
    assert loaded.prompt_id == "reporting.extract.v001"


def test_reporting_extract_loads_v003() -> None:
    loaded = load_prompt("reporting.extract", repo_root=REPO_ROOT)
    assert "facts_v003.md" in str(
        load_registry(REPO_ROOT)["reporting.extract"].file
    )
    assert "Graph facts" in loaded.stage_text
    assert "graph_facts" in loaded.stage_text
    assert 'quotation mark as \\"' in loaded.stage_text

    pinned = load_prompt(
        "reporting.extract.v002",
        repo_root=REPO_ROOT,
        allow_retired=True,
    )
    assert pinned.prompt_id == "reporting.extract.v002"
    assert "Graph facts" not in pinned.stage_text


def _manual_render(stage_rel: str, component_rels: list[str]) -> str:
    """Reproduce notebook 09 concatenation against files under assets/prompts."""
    base = REPO_ROOT / "assets" / "prompts"
    stage = (base / stage_rel).read_text(encoding="utf-8")
    components = [(base / rel).read_text(encoding="utf-8") for rel in component_rels]
    return render_system_prompt(stage, components)


def test_reporting_render_matches_notebook09_concatenation() -> None:
    cases = {
        "reporting.extract": (
            "reporting/extraction/facts_v003.md",
            ["shared/scope_application_rules.md"],
        ),
        "reporting.write": (
            "reporting/writing/write_v004.md",
            [
                "shared/scope_application_rules.md",
                "shared/narrative_rules.md",
            ],
        ),
        "reporting.edit": (
            "reporting/editing/edit_v002.md",
            [],
        ),
    }
    for prompt_id, (stage_rel, comps) in cases.items():
        expected = _manual_render(stage_rel, comps)
        expected_fp = hashlib.sha256(expected.encode("utf-8")).hexdigest()[:16]
        loaded = load_prompt(prompt_id, repo_root=REPO_ROOT)
        assert loaded.rendered == expected
        assert loaded.fingerprint == expected_fp
        assert fingerprint(loaded.rendered) == expected_fp


LINKKG_FRAME_SAMPLES = [
    (
        "linkkg.stage_a.actors",
        "linkkg/shared/stage_a_frame_v002.md",
        '"mentions"',
    ),
    (
        "linkkg.stage_a.concepts",
        "linkkg/shared/stage_a_frame_v002.md",
        '"mentions"',
    ),
    (
        "linkkg.stage_b.actors",
        "linkkg/shared/stage_b_frame_v002.md",
        '"decisions"',
    ),
    (
        "linkkg.stage_b.concepts",
        "linkkg/shared/stage_b_frame_v001.md",
        '"mappings"',
    ),
]


def test_linkkg_stage_frames_compose_without_duplication() -> None:
    """Stage A/B category files are deltas; frames are first components."""
    registry = load_registry(REPO_ROOT)
    prompts_base = REPO_ROOT / "assets" / "prompts"
    for prompt_id, frame_rel, output_marker in LINKKG_FRAME_SAMPLES:
        entry = registry[prompt_id]
        assert entry.status == "experimental"
        assert entry.components[0] == frame_rel

        stage_text = (prompts_base / entry.file).read_text(encoding="utf-8")
        frame_text = (prompts_base / frame_rel).read_text(encoding="utf-8")
        assert "```json" not in stage_text
        assert output_marker not in stage_text
        assert output_marker in frame_text

        loaded = load_prompt(
            prompt_id, repo_root=REPO_ROOT, allow_experimental=True
        )
        assert frame_text in loaded.rendered
        assert loaded.rendered.count(output_marker) == frame_text.count(
            output_marker
        )
        assert loaded.stage_text == stage_text
        assert loaded.component_texts[0] == frame_text


def test_section_spec_path() -> None:
    path = section_spec_path("3_1", REPO_ROOT)
    assert path == REPO_ROOT / "assets" / "specifications" / "sections" / "3_1.yml"
    assert path.is_file()


def test_ontology_dir_contents() -> None:
    ont = ontology_dir(REPO_ROOT)
    assert (ont / "20260926_parse_entities_v2.csv").is_file()
    assert (ont / "20260926_parse_relationships.csv").is_file()
    assert not (ont / "20260926_parse_entities.csv").exists()
    archive = REPO_ROOT / "schemas" / "archive" / "20260926_parse_entities.csv"
    assert archive.is_file()
