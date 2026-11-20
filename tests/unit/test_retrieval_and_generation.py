"""Tests for the shared retrieval and generation scope YAML."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from rsrs.platform.knowledge_graph import load_knowledge_graph_policy
from rsrs.platform.retrieval_and_generation import (
    CONFIG_FILENAME,
    load_retrieval_and_generation,
    retrieval_and_generation_path,
)
from rsrs.platform.runtime import find_repo_root


def _write_scope(
    repo: Path,
    *,
    countries: list[str] | None = None,
    sections: list[str] | None = None,
    mode: object = "identity",
    extra_kg: str = "",
    extra_top: str = "",
    text: str | None = None,
) -> Path:
    path = repo / "assets" / "specifications" / CONFIG_FILENAME
    path.parent.mkdir(parents=True, exist_ok=True)
    if text is None:
        countries = countries if countries is not None else ["GN"]
        sections = sections if sections is not None else ["3_1"]
        country_lines = "".join(f"  - {c}\n" for c in countries)
        section_lines = "".join(f"  - '{s}'\n" for s in sections)
        text = (
            f"countries:\n{country_lines}"
            f"sections:\n{section_lines}"
            "writing_steps:\n"
            "  2: School Infrastructure Policy\n"
            "  3: Construction Environment\n"
            "  4: Financial Environment\n"
            "reporting:\n"
            "  model: databricks-claude-sonnet-5-5\n"
            "knowledge_graph:\n"
            f"  mode: {mode}\n"
            f"{extra_kg}{extra_top}"
        )
    path.write_text(text, encoding="utf-8")
    return path


def _notebook_code(relative: str) -> str:
    path = find_repo_root() / "notebooks" / relative
    nb = json.loads(path.read_text(encoding="utf-8"))
    return "\n".join(
        "".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"
    )


def test_repo_scope_loads() -> None:
    scope = load_retrieval_and_generation()
    assert scope.countries == ("GN",)
    assert scope.sections == (
        "3_1",
        "3_2",
        "4_1",
        "4_2",
        "4_3",
        "5_1",
        "5_2",
    )
    assert scope.knowledge_graph.mode == "identity"
    assert scope.reporting_model == "databricks-claude-sonnet-5-5"
    assert scope.writing_steps[2] == "School Infrastructure Policy"
    assert scope.writing_steps[3] == "Construction Environment"
    assert scope.writing_steps[4] == "Financial Environment"
    assert retrieval_and_generation_path().name == CONFIG_FILENAME


def test_normalizes_country_codes_and_dedupes(tmp_path: Path) -> None:
    _write_scope(
        tmp_path,
        countries=["gn", "GN", "BF"],
        sections=["3_1", "3_1", "3_2"],
    )
    scope = load_retrieval_and_generation(tmp_path)
    assert scope.countries == ("GN", "BF")
    assert scope.sections == ("3_1", "3_2")


def test_unquoted_section_stem_raises(tmp_path: Path) -> None:
    path = tmp_path / "assets" / "specifications" / CONFIG_FILENAME
    path.parent.mkdir(parents=True)
    path.write_text(
        "countries:\n  - GN\nsections:\n  - 3_1\n"
        "writing_steps:\n  2: School Infrastructure Policy\n"
        "reporting:\n  model: databricks-claude-sonnet-5-5\n"
        "knowledge_graph:\n  mode: identity\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="quoted strings"):
        load_retrieval_and_generation(tmp_path)


def test_missing_writing_steps_raise(tmp_path: Path) -> None:
    path = tmp_path / "assets" / "specifications" / CONFIG_FILENAME
    path.parent.mkdir(parents=True)
    path.write_text(
        "countries:\n  - GN\nsections:\n  - '3_1'\n"
        "reporting:\n  model: databricks-claude-sonnet-5-5\n"
        "knowledge_graph:\n  mode: identity\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="writing_steps"):
        load_retrieval_and_generation(tmp_path)


def test_empty_countries_raise(tmp_path: Path) -> None:
    _write_scope(tmp_path, countries=[])
    with pytest.raises(ValueError, match="countries must be a nonempty list"):
        load_retrieval_and_generation(tmp_path)


def test_extra_top_level_keys_raise(tmp_path: Path) -> None:
    _write_scope(tmp_path, extra_top="overwrite: true\n")
    with pytest.raises(ValueError, match="Unknown keys"):
        load_retrieval_and_generation(tmp_path)


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="Retrieval and generation config"):
        load_retrieval_and_generation(tmp_path)


def test_load_knowledge_graph_policy_reads_nested_mode(tmp_path: Path) -> None:
    _write_scope(tmp_path, mode="graph")
    policy = load_knowledge_graph_policy(tmp_path)
    assert policy.mode == "graph"
    assert policy.graph_expansion is True


def test_missing_reporting_model_raises(tmp_path: Path) -> None:
    path = tmp_path / "assets" / "specifications" / CONFIG_FILENAME
    path.parent.mkdir(parents=True)
    path.write_text(
        "countries:\n  - GN\nsections:\n  - '3_1'\n"
        "writing_steps:\n  2: School Infrastructure Policy\n"
        "knowledge_graph:\n  mode: identity\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="reporting must be a mapping"):
        load_retrieval_and_generation(tmp_path)


def test_empty_reporting_model_raises(tmp_path: Path) -> None:
    path = tmp_path / "assets" / "specifications" / CONFIG_FILENAME
    path.parent.mkdir(parents=True)
    path.write_text(
        "countries:\n  - GN\nsections:\n  - '3_1'\n"
        "writing_steps:\n  2: School Infrastructure Policy\n"
        "reporting:\n  model: '  '\n"
        "knowledge_graph:\n  mode: identity\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="reporting.model must be a nonempty"):
        load_retrieval_and_generation(tmp_path)


def test_notebooks_08_through_11_load_shared_yaml() -> None:
    notebooks = (
        "50_retrieval/08_retrieve.ipynb",
        "60_reporting/09_generate_sections.ipynb",
        "70_publishing/10_assemble_markdown.ipynb",
        "70_publishing/11_convert_to_doc.ipynb",
    )
    for relative in notebooks:
        code = _notebook_code(relative)
        assert "load_retrieval_and_generation" in code
        assert "ENABLED_COUNTRIES = list(SCOPE.countries)" in code
        assert "ENABLED_SECTIONS = list(SCOPE.sections)" in code
        assert "['3_1', '3_2'" not in code
        assert "ENABLED_COUNTRIES: list" not in code


def test_notebook_09_reads_reporting_model_from_yaml() -> None:
    code = _notebook_code("60_reporting/09_generate_sections.ipynb")
    assert "SCOPE.reporting_model" in code
    assert "stage_models=STAGE_MODELS" in code
    assert "'model': 'databricks-" not in code
    assert '"model": "databricks-' not in code
