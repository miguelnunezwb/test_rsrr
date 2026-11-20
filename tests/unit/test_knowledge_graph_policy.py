"""Tests for the shared knowledge graph mode YAML."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from rsrs.platform.knowledge_graph import (
    ALLOWED_MODES,
    assert_retrieval_matches_policy,
    knowledge_graph_policy_path,
    load_knowledge_graph_policy,
)
from rsrs.platform.retrieval_and_generation import CONFIG_FILENAME
from rsrs.platform.runtime import find_repo_root


def _write_policy(repo: Path, *, mode: object, extra_kg: str = "") -> Path:
    path = repo / "assets" / "specifications" / CONFIG_FILENAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "countries:\n"
        "  - GN\n"
        "sections:\n"
        "  - '3_1'\n"
        "writing_steps:\n"
        "  2: School Infrastructure Policy\n"
        "reporting:\n"
        "  model: databricks-claude-sonnet-5-5\n"
        "knowledge_graph:\n"
        f"  mode: {mode}\n"
        f"{extra_kg}",
        encoding="utf-8",
    )
    return path


def test_repo_policy_loads() -> None:
    policy = load_knowledge_graph_policy()
    assert policy.mode in ALLOWED_MODES
    assert "sources" not in policy.as_record()
    assert knowledge_graph_policy_path().name == CONFIG_FILENAME


def test_identity_mode_flags(tmp_path: Path) -> None:
    _write_policy(tmp_path, mode="identity")
    record = load_knowledge_graph_policy(tmp_path).as_record()
    assert record == {
        "mode": "identity",
        "actor_matching": True,
        "graph_expansion": False,
        "confirmed_parent": False,
        "likely_parent_mode": "off",
        "use_graph_facts": False,
    }


def test_graph_mode_turns_expansion_and_facts_on(tmp_path: Path) -> None:
    _write_policy(tmp_path, mode="graph")
    policy = load_knowledge_graph_policy(tmp_path)
    assert policy.mode == "graph"
    assert policy.graph_expansion is True
    assert policy.confirmed_parent is True
    assert policy.use_graph_facts is True
    assert policy.actor_matching is True


def test_none_mode_turns_actor_matching_off(tmp_path: Path) -> None:
    _write_policy(tmp_path, mode="none")
    policy = load_knowledge_graph_policy(tmp_path)
    assert policy.actor_matching is False
    assert policy.graph_expansion is False
    assert policy.use_graph_facts is False


@pytest.mark.parametrize("mode", ["", "partial", "full", 1])
def test_invalid_mode_raises(tmp_path: Path, mode: object) -> None:
    _write_policy(tmp_path, mode=mode)
    with pytest.raises(ValueError, match="mode must be one of"):
        load_knowledge_graph_policy(tmp_path)


def test_extra_yaml_keys_raise(tmp_path: Path) -> None:
    _write_policy(tmp_path, mode="identity", extra_kg="  sources: [06a]\n")
    with pytest.raises(ValueError, match="Unknown keys"):
        load_knowledge_graph_policy(tmp_path)


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="Retrieval and generation config"):
        load_knowledge_graph_policy(tmp_path)


def test_assert_retrieval_matches_policy(tmp_path: Path) -> None:
    _write_policy(tmp_path, mode="identity")
    policy = load_knowledge_graph_policy(tmp_path)
    assert_retrieval_matches_policy(
        {"meta": {"knowledge_graph": {"mode": "identity"}}},
        policy,
        where="GN_3_1.json",
    )
    assert_retrieval_matches_policy(
        {
            "artifact_metadata": {
                "knowledge_graph": {"mode": "identity"}
            }
        },
        policy,
        where="GN_3_1.json",
    )
    with pytest.raises(ValueError, match="Re-run notebook 08"):
        assert_retrieval_matches_policy(
            {"meta": {"knowledge_graph": {"mode": "graph"}}},
            policy,
            where="GN_3_1.json",
        )
    with pytest.raises(ValueError, match="knowledge_graph.mode is None"):
        assert_retrieval_matches_policy({}, policy, where="GN_3_1.json")


def test_allowed_modes_are_fixed() -> None:
    assert ALLOWED_MODES == ("none", "identity", "graph")


def _notebook_code(relative: str) -> str:
    path = find_repo_root() / "notebooks" / relative
    nb = json.loads(path.read_text(encoding="utf-8"))
    return "\n".join(
        "".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"
    )


def test_notebooks_08_and_09_have_no_local_kg_flags() -> None:
    code08 = _notebook_code("50_retrieval/08_retrieve.ipynb")
    code09 = _notebook_code("60_reporting/09_generate_sections.ipynb")
    for name in (
        "ENABLE_GRAPH_EXPANSION",
        "ENABLE_CONFIRMED_PARENT",
        "LIKELY_PARENT_MODE",
        "USE_GRAPH_FACTS",
    ):
        assert name not in code08
        assert name not in code09
    assert "KG_POLICY = SCOPE.knowledge_graph" in code08
    assert "KG_POLICY = SCOPE.knowledge_graph" in code09
