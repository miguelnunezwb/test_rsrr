"""Load the live retrieval and generation scope for notebooks 08 through 11.

The YAML at ``assets/specifications/retrieval_and_generation.yml`` lists
countries, section stems, writing step names, the reporting model, and
the knowledge graph mode. Notebooks 08 through 11 read that file. This
module does not use Spark.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from rsrs.platform.knowledge_graph import (
    KnowledgeGraphPolicy,
    parse_knowledge_graph_policy,
)
from rsrs.platform.runtime import find_repo_root, specifications_dir

CONFIG_FILENAME = "retrieval_and_generation.yml"
_TOP_KEYS = frozenset(
    {
        "countries",
        "sections",
        "writing_steps",
        "knowledge_graph",
        "reporting",
    }
)


@dataclass(frozen=True)
class RetrievalAndGeneration:
    """Resolved countries, sections, step names, model, and graph flags."""

    countries: tuple[str, ...]
    sections: tuple[str, ...]
    writing_steps: dict[int, str]
    knowledge_graph: KnowledgeGraphPolicy
    reporting_model: str


def retrieval_and_generation_path(repo_root: Path | None = None) -> Path:
    """Return the path to ``retrieval_and_generation.yml``.

    Takes an optional repo root. Finds the repo root when omitted.
    Returns a Path. This function writes no files.
    """
    return specifications_dir(repo_root) / CONFIG_FILENAME


def load_retrieval_and_generation(
    repo_root: Path | None = None,
) -> RetrievalAndGeneration:
    """Load countries, sections, step names, model, and graph mode.

    Takes an optional repo root. Finds the repo root when omitted.
    Returns a :class:`RetrievalAndGeneration`.
    Raises ``FileNotFoundError`` when the YAML file is missing.
    Raises ``ValueError`` when a required field is missing or invalid.
    """
    root = repo_root or find_repo_root()
    path = retrieval_and_generation_path(root)
    if not path.is_file():
        raise FileNotFoundError(
            f"Retrieval and generation config not found: {path}"
        )

    raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(
            f"Retrieval and generation config must be a mapping: {path}"
        )

    extra = set(raw) - _TOP_KEYS
    if extra:
        names = ", ".join(sorted(extra))
        raise ValueError(
            f"Unknown keys in retrieval and generation config ({names}): {path}"
        )

    countries = _unique_codes(raw.get("countries"), field="countries", path=path)
    sections = _unique_stems(raw.get("sections"), path=path)
    writing_steps = _writing_steps(raw.get("writing_steps"), path=path)
    kg = parse_knowledge_graph_policy(raw.get("knowledge_graph"), path=path)
    reporting_model = _reporting_model(raw.get("reporting"), path=path)
    return RetrievalAndGeneration(
        countries=countries,
        sections=sections,
        writing_steps=writing_steps,
        knowledge_graph=kg,
        reporting_model=reporting_model,
    )


def _reporting_model(raw: Any, *, path: Path) -> str:
    """Return the notebook 09 Databricks serving endpoint name.

    Takes the YAML ``reporting`` mapping and the file path for errors.
    Returns a nonempty model string. This function writes no files.
    """
    if not isinstance(raw, dict):
        raise ValueError(f"reporting must be a mapping: {path}")
    extra = set(raw) - {"model"}
    if extra:
        names = ", ".join(sorted(extra))
        raise ValueError(
            f"Unknown keys in reporting ({names}): {path}"
        )
    model = raw.get("model")
    if not isinstance(model, str) or not model.strip():
        raise ValueError(
            f"reporting.model must be a nonempty string: {path}"
        )
    return model.strip()


def _writing_steps(raw: Any, *, path: Path) -> dict[int, str]:
    """Return writing step numbers mapped to display names.

    Takes the YAML mapping and the file path for errors.
    Returns a dict keyed by step number. This function writes no files.
    """
    if not isinstance(raw, dict) or not raw:
        raise ValueError(f"writing_steps must be a nonempty mapping: {path}")
    out: dict[int, str] = {}
    for key, value in raw.items():
        try:
            step = int(key)
        except (TypeError, ValueError):
            raise ValueError(
                f"writing_steps keys must be integers: {path}"
            ) from None
        name = str(value or "").strip()
        if not name:
            raise ValueError(
                f"writing_steps values must be nonempty strings: {path}"
            )
        out[step] = name
    return out


def _unique_codes(raw: Any, *, field: str, path: Path) -> tuple[str, ...]:
    """Return a nonempty tuple of unique uppercase codes.

    Takes the YAML list, the field name, and the file path for errors.
    Returns codes in first-seen order. This function writes no files.
    """
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"{field} must be a nonempty list: {path}")
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if isinstance(item, (int, float)) or item is None:
            raise ValueError(f"{field} values must be strings: {path}")
        code = str(item).strip().upper()
        if not code:
            raise ValueError(f"{field} values must be nonempty strings: {path}")
        if code in seen:
            continue
        seen.add(code)
        out.append(code)
    if not out:
        raise ValueError(f"{field} must be a nonempty list: {path}")
    return tuple(out)


def _unique_stems(raw: Any, *, path: Path) -> tuple[str, ...]:
    """Return a nonempty tuple of unique section stems.

    Takes the YAML list and the file path for errors. Quote stems such
    as ``'3_1'`` so YAML does not parse them as numbers.
    Returns stems in first-seen order. This function writes no files.
    """
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"sections must be a nonempty list: {path}")
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if isinstance(item, (int, float)):
            raise ValueError(
                "Section stems must be quoted strings such as '3_1': "
                f"{path}"
            )
        if item is None:
            raise ValueError(f"sections values must be strings: {path}")
        stem = str(item).strip()
        if not stem:
            raise ValueError(
                f"sections values must be nonempty strings: {path}"
            )
        if stem in seen:
            continue
        seen.add(stem)
        out.append(stem)
    if not out:
        raise ValueError(f"sections must be a nonempty list: {path}")
    return tuple(out)
