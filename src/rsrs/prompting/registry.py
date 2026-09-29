"""Load prompt entries from the explicit registry file.

This module reads ``assets/prompts/registry.yml``. It does not scan prompt
directories. Call :func:`load_registry` to read every entry. Call
:func:`get_entry` to fetch one entry by id.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from rsrs.platform.runtime import find_repo_root, prompts_dir


@dataclass(frozen=True)
class PromptEntry:
    """One prompt declared in ``assets/prompts/registry.yml``.

    Stores the logical id, file path, shared components, status, and
    description for one registry entry.
    """

    prompt_id: str
    file: str
    components: tuple[str, ...]
    status: str
    description: str = ""

    @property
    def is_active(self) -> bool:
        return self.status == "active"

    @property
    def is_retired(self) -> bool:
        return self.status == "retired"


def _registry_path(repo_root: Path | None = None) -> Path:
    """Return the path to ``registry.yml`` under the prompts directory."""
    return prompts_dir(repo_root) / "registry.yml"


def load_registry(repo_root: Path | None = None) -> dict[str, PromptEntry]:
    """Load all prompt entries from the registry file.

    Takes an optional ``repo_root`` path. Finds the repo root when omitted.
    Returns a dict keyed by prompt id. Each value is a :class:`PromptEntry`.
    Raises ``FileNotFoundError`` when the registry file is missing.
    Raises ``ValueError`` when the file has invalid shape or field values.
    """
    root = repo_root or find_repo_root()
    path = _registry_path(root)
    if not path.is_file():
        raise FileNotFoundError(f"Prompt registry not found: {path}")

    raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or "prompts" not in raw:
        raise ValueError(f"Registry must be a mapping with a 'prompts' key: {path}")

    prompts = raw["prompts"]
    if not isinstance(prompts, dict):
        raise ValueError(f"'prompts' must be a mapping: {path}")

    out: dict[str, PromptEntry] = {}
    for prompt_id, body in prompts.items():
        if not isinstance(body, dict):
            raise ValueError(f"Prompt entry {prompt_id!r} must be a mapping")
        file_rel = body.get("file")
        if not file_rel or not isinstance(file_rel, str):
            raise ValueError(f"Prompt entry {prompt_id!r} requires a string 'file'")
        status = body.get("status", "active")
        if status not in {"active", "experimental", "retired"}:
            raise ValueError(
                f"Prompt entry {prompt_id!r} has invalid status {status!r}"
            )
        components = body.get("components") or []
        if not isinstance(components, list) or not all(
            isinstance(c, str) for c in components
        ):
            raise ValueError(
                f"Prompt entry {prompt_id!r} 'components' must be a list of strings"
            )
        description = body.get("description") or ""
        out[prompt_id] = PromptEntry(
            prompt_id=prompt_id,
            file=file_rel,
            components=tuple(components),
            status=status,
            description=str(description),
        )
    return out


def get_entry(
    prompt_id: str,
    *,
    repo_root: Path | None = None,
    allow_retired: bool = False,
    allow_experimental: bool = True,
) -> PromptEntry:
    """Return one registry entry and check its status.

    Takes a ``prompt_id`` string and optional ``repo_root`` path.
    Use ``allow_retired`` to load retired prompts. Use ``allow_experimental``
    to block experimental prompts.
    Returns a :class:`PromptEntry` for the id.
    Raises ``KeyError`` when the id is missing.
    Raises ``PermissionError`` when status rules block the entry.
    """
    registry = load_registry(repo_root)
    if prompt_id not in registry:
        raise KeyError(f"Unknown prompt id: {prompt_id!r}")
    entry = registry[prompt_id]
    if entry.status == "retired" and not allow_retired:
        raise PermissionError(
            f"Prompt {prompt_id!r} is retired and cannot be selected by default"
        )
    if entry.status == "experimental" and not allow_experimental:
        raise PermissionError(
            f"Prompt {prompt_id!r} is experimental; pass allow_experimental=True"
        )
    return entry
