"""Locate the repository root and standard asset directories.

Walks parent paths or reads DATABRICKS_PROJECT_ROOT to find the repo.
Returns Path objects for assets, prompts, ontology, and section specs.
"""

from __future__ import annotations

import os
from pathlib import Path


_SETUP_MARKER = "setup.py"


def _looks_like_repo_root(candidate: Path) -> bool:
    """Return True when candidate is the project root.

    Local checkouts have setup.py.
    Databricks uploads convert that file into a workspace notebook named setup.
    Also accept a root that has both src/rsrs and assets/prompts/registry.yml.
    """
    if (candidate / _SETUP_MARKER).is_file():
        return True
    return (candidate / "src" / "rsrs").is_dir() and (
        candidate / "assets" / "prompts" / "registry.yml"
    ).is_file()


def find_repo_root(start: Path | str | None = None) -> Path:
    """Walk parents from start until the repo root is found.

    Takes an optional start path. When omitted, uses the current directory.
    Also checks DATABRICKS_PROJECT_ROOT from the environment.
    Under Databricks, retries under /Workspace when the cwd path includes it.
    Returns the resolved repo root Path.
    Raises FileNotFoundError when no root markers are found.
    """
    env = os.environ.get("DATABRICKS_PROJECT_ROOT")
    if env:
        root = Path(env).resolve()
        if _looks_like_repo_root(root):
            return root

    cur = Path(start or Path.cwd()).resolve()
    if cur.is_file():
        cur = cur.parent

    for candidate in [cur, *cur.parents]:
        if _looks_like_repo_root(candidate):
            return candidate

    # Databricks notebooks sometimes report a path under /Workspace.
    workspace_prefix = Path("/Workspace")
    if not str(cur).startswith(str(workspace_prefix)):
        ws_cur = workspace_prefix / str(cur).lstrip("/")
        for candidate in [ws_cur, *ws_cur.parents]:
            if _looks_like_repo_root(candidate):
                return candidate

    raise FileNotFoundError(
        "Cannot locate repo root (setup.py or assets/prompts/registry.yml "
        "not found). Set DATABRICKS_PROJECT_ROOT or run from the repository."
    )


def assets_dir(repo_root: Path | None = None) -> Path:
    """Return the assets directory under the repo root.

    Takes an optional repo_root. When omitted, finds the repo root first.
    Returns a Path to the assets folder.
    """
    return (repo_root or find_repo_root()) / "assets"


def prompts_dir(repo_root: Path | None = None) -> Path:
    """Return the prompts directory under assets.

    Takes an optional repo_root. When omitted, finds the repo root first.
    Returns a Path to the assets/prompts folder.
    """
    return assets_dir(repo_root) / "prompts"


def specifications_dir(repo_root: Path | None = None) -> Path:
    """Return the specifications directory under assets.

    Takes an optional repo_root. When omitted, finds the repo root first.
    Returns a Path to the assets/specifications folder.
    """
    return assets_dir(repo_root) / "specifications"


def ontology_dir(repo_root: Path | None = None) -> Path:
    """Return the ontology CSV directory under schemas.

    Takes an optional repo_root. When omitted, finds the repo root first.
    Returns a Path to the schemas/ontology folder.
    """
    return (repo_root or find_repo_root()) / "schemas" / "ontology"


def section_spec_path(section_stem: str, repo_root: Path | None = None) -> Path:
    """Return the path to a section specification YAML file.

    Takes a section_stem name and an optional repo_root.
    Returns a Path to assets/specifications/sections/{stem}.yml.
    """
    return specifications_dir(repo_root) / "sections" / f"{section_stem}.yml"
