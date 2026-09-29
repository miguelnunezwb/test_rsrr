"""Platform helpers for repo root and asset path resolution.

Re-exports find_repo_root and path helpers from rsrs.platform.runtime.
"""

from rsrs.platform.runtime import (
    assets_dir,
    find_repo_root,
    ontology_dir,
    prompts_dir,
    section_spec_path,
    specifications_dir,
)

__all__ = [
    "assets_dir",
    "find_repo_root",
    "ontology_dir",
    "prompts_dir",
    "section_spec_path",
    "specifications_dir",
]
