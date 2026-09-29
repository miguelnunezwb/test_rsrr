"""Load and render prompts by logical registry id.

Reads the registry, loads prompt files from disk, and builds the final text.
Use :func:`render_prompt` or :func:`load_prompt` to get a :class:`LoadedPrompt`.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from rsrs.platform.runtime import find_repo_root, prompts_dir
from rsrs.prompting.fingerprints import fingerprint
from rsrs.prompting.registry import PromptEntry, get_entry
from rsrs.prompting.renderer import render_system_prompt


@dataclass(frozen=True)
class LoadedPrompt:
    """A fully resolved prompt ready for a model call.

    Holds the prompt id, registry entry, raw stage text, component texts,
    rendered system prompt, and its fingerprint hash.
    """

    prompt_id: str
    entry: PromptEntry
    stage_text: str
    component_texts: tuple[str, ...]
    rendered: str
    fingerprint: str


def _read_text(path: Path, label: str) -> str:
    """Read a UTF-8 text file from disk.

    Takes a file path and a label for error messages.
    Returns the file contents as a string.
    Raises ``FileNotFoundError`` when the file does not exist.
    """
    if not path.is_file():
        raise FileNotFoundError(f"{label} not found: {path}")
    return path.read_text(encoding="utf-8")


def render_prompt(
    prompt_id: str,
    *,
    repo_root: Path | None = None,
    allow_retired: bool = False,
    allow_experimental: bool = True,
) -> LoadedPrompt:
    """Load a prompt by id and return the rendered result.

    Takes a ``prompt_id`` string and optional ``repo_root`` path.
    Use ``allow_retired`` to load retired prompts. Use ``allow_experimental``
    to block experimental prompts.
    Returns a :class:`LoadedPrompt` with rendered text and fingerprint.
    """
    root = repo_root or find_repo_root()
    entry = get_entry(
        prompt_id,
        repo_root=root,
        allow_retired=allow_retired,
        allow_experimental=allow_experimental,
    )
    base = prompts_dir(root)
    stage_path = base / entry.file
    stage_text = _read_text(stage_path, f"Stage prompt [{prompt_id}]")

    component_texts: list[str] = []
    for rel in entry.components:
        component_texts.append(_read_text(base / rel, f"Component [{rel}]"))

    rendered = render_system_prompt(stage_text, component_texts)
    return LoadedPrompt(
        prompt_id=prompt_id,
        entry=entry,
        stage_text=stage_text,
        component_texts=tuple(component_texts),
        rendered=rendered,
        fingerprint=fingerprint(rendered),
    )


def load_prompt(
    prompt_id: str,
    *,
    repo_root: Path | None = None,
    allow_retired: bool = False,
    allow_experimental: bool = True,
) -> LoadedPrompt:
    """Load and render a prompt. Same behavior as :func:`render_prompt`."""
    return render_prompt(
        prompt_id,
        repo_root=repo_root,
        allow_retired=allow_retired,
        allow_experimental=allow_experimental,
    )
