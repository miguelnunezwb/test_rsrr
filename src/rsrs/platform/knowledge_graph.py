"""Parse the live knowledge graph mode for notebooks 08 and 09.

The YAML at ``assets/specifications/retrieval_and_generation.yml`` holds
``knowledge_graph.mode``. Allowed values are ``none``, ``identity``, and
``graph``. Python maps each mode to the flags those notebooks use.
This module does not use Spark.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from rsrs.platform.runtime import find_repo_root

ALLOWED_MODES = ("none", "identity", "graph")

_MODE_FLAGS: dict[str, dict[str, Any]] = {
    "none": {
        "actor_matching": False,
        "graph_expansion": False,
        "confirmed_parent": False,
        "likely_parent_mode": "off",
        "use_graph_facts": False,
    },
    "identity": {
        "actor_matching": True,
        "graph_expansion": False,
        "confirmed_parent": False,
        "likely_parent_mode": "off",
        "use_graph_facts": False,
    },
    "graph": {
        "actor_matching": True,
        "graph_expansion": True,
        "confirmed_parent": True,
        "likely_parent_mode": "off",
        "use_graph_facts": True,
    },
}


@dataclass(frozen=True)
class KnowledgeGraphPolicy:
    """Resolved knowledge graph flags for one run."""

    mode: str
    actor_matching: bool
    graph_expansion: bool
    confirmed_parent: bool
    likely_parent_mode: str
    use_graph_facts: bool

    def as_record(self) -> dict[str, Any]:
        """Return the object stored on retrieval JSON and run.json."""
        return {
            "mode": self.mode,
            "actor_matching": self.actor_matching,
            "graph_expansion": self.graph_expansion,
            "confirmed_parent": self.confirmed_parent,
            "likely_parent_mode": self.likely_parent_mode,
            "use_graph_facts": self.use_graph_facts,
        }


def parse_knowledge_graph_policy(
    raw: Any,
    *,
    path: Path,
) -> KnowledgeGraphPolicy:
    """Return a policy from the nested ``knowledge_graph`` mapping.

    Takes the mapping and the YAML path used in error text.
    Returns a :class:`KnowledgeGraphPolicy`.
    Raises ``ValueError`` when ``mode`` is missing or not allowed.
    This function writes no files.
    """
    if not isinstance(raw, dict):
        raise ValueError(f"knowledge_graph must be a mapping: {path}")

    extra = set(raw) - {"mode"}
    if extra:
        names = ", ".join(sorted(extra))
        raise ValueError(
            f"Unknown keys in knowledge_graph ({names}): {path}"
        )

    mode = raw.get("mode")
    if mode not in _MODE_FLAGS:
        allowed = ", ".join(ALLOWED_MODES)
        raise ValueError(
            f"knowledge_graph.mode must be one of {allowed}: {path}"
        )

    flags = _MODE_FLAGS[mode]
    return KnowledgeGraphPolicy(mode=mode, **flags)


def knowledge_graph_policy_path(repo_root: Path | None = None) -> Path:
    """Return the YAML path that holds ``knowledge_graph.mode``.

    Takes an optional repo root. Finds the repo root when omitted.
    Returns a Path. This function writes no files.
    """
    from rsrs.platform.retrieval_and_generation import (
        retrieval_and_generation_path,
    )

    return retrieval_and_generation_path(repo_root)


def load_knowledge_graph_policy(
    repo_root: Path | None = None,
) -> KnowledgeGraphPolicy:
    """Load the live knowledge graph policy from YAML.

    Takes an optional repo root. Finds the repo root when omitted.
    Returns a :class:`KnowledgeGraphPolicy`.
    Raises ``FileNotFoundError`` when the YAML file is missing.
    Raises ``ValueError`` when ``mode`` is missing or not allowed.
    """
    from rsrs.platform.retrieval_and_generation import (
        load_retrieval_and_generation,
    )

    root = repo_root or find_repo_root()
    return load_retrieval_and_generation(root).knowledge_graph


def retrieval_knowledge_graph(artifact: Mapping[str, Any]) -> dict[str, Any]:
    """Return the ``knowledge_graph`` object from a retrieval artifact.

    Takes a retrieval JSON mapping. Returns the nested object, or ``{}``.
    This function writes no files.
    """
    meta = artifact.get("artifact_metadata")
    if not isinstance(meta, dict):
        meta = artifact.get("meta")
    if not isinstance(meta, dict):
        return {}
    kg = meta.get("knowledge_graph")
    if not isinstance(kg, dict):
        return {}
    return dict(kg)


def assert_retrieval_matches_policy(
    artifact: Mapping[str, Any],
    policy: KnowledgeGraphPolicy,
    *,
    where: str,
) -> None:
    """Raise when a retrieval file was built under a different mode.

    Takes a retrieval artifact, the live policy, and a path label.
    Returns None when the modes match.
    Raises ``ValueError`` when the retrieval file has no mode, or a
    different mode.
    """
    mode = retrieval_knowledge_graph(artifact).get("mode")
    if mode == policy.mode:
        return
    raise ValueError(
        f"{where}: retrieval knowledge_graph.mode is {mode!r}, "
        f"but retrieval_and_generation.yml knowledge_graph.mode is "
        f"{policy.mode!r}. "
        "Re-run notebook 08 after you change the YAML."
    )
