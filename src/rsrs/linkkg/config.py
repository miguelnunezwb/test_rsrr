"""Load project profile settings for LINK-KG.

Reads YAML or mapping data for language, predicates, and locale settings.
Returns a ProjectProfile with no silent regional defaults on the no-config path.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Optional, Union

from rsrs.linkkg.ontology import INITIAL_PREDICATE_ALLOWLIST

# Example RSRS profile path for notebooks.
# load_project_profile(None) never auto-loads this file.
DEFAULT_PROFILE_RELATIVE = Path("assets/prompts/linkkg/project/rsrs_profile.yml")


@dataclass(frozen=True)
class ProjectProfile:
    """Runtime project context from an explicit YAML path or dict.

    When no profile is provided, fields stay empty or neutral.
    French or West Africa values must come from an explicit config file or dict.
    The no-config path never applies silent code defaults for those values.
    """

    administrative_levels: tuple[str, ...] = ()
    source_language: str = ""
    output_language: str = ""
    enabled_predicates: frozenset[str] = field(
        default_factory=lambda: INITIAL_PREDICATE_ALLOWLIST
    )
    locale_component: Optional[str] = None
    project_name: str = ""
    extra: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "ProjectProfile":
        """Build a ProjectProfile from a plain mapping.

        Takes a mapping such as parsed YAML data.
        Returns a ProjectProfile with known fields filled and extra keys kept.
        """
        preds = data.get("enabled_predicates")
        if preds is None:
            enabled = INITIAL_PREDICATE_ALLOWLIST
        else:
            enabled = frozenset(str(p).strip() for p in preds if str(p).strip())

        levels = data.get("administrative_levels") or ()
        if isinstance(levels, str):
            levels_t = (levels,)
        else:
            levels_t = tuple(str(x) for x in levels)

        known = {
            "administrative_levels",
            "source_language",
            "output_language",
            "enabled_predicates",
            "locale_component",
            "project_name",
        }
        extra = {k: v for k, v in data.items() if k not in known}

        return cls(
            administrative_levels=levels_t,
            source_language=str(data.get("source_language") or ""),
            output_language=str(data.get("output_language") or ""),
            enabled_predicates=enabled,
            locale_component=(
                str(data["locale_component"])
                if data.get("locale_component") is not None
                else None
            ),
            project_name=str(data.get("project_name") or ""),
            extra=extra,
        )


def load_project_profile(
    source: Union[Path, str, Mapping[str, Any], None] = None,
    *,
    repo_root: Path | str | None = None,
) -> ProjectProfile:
    """Load a ProjectProfile from a path, mapping, or none.

    When source is None, returns an empty neutral profile.
    The predicate set defaults to INITIAL_PREDICATE_ALLOWLIST.
    This path never auto-loads rsrs_profile.yml. Notebooks must pass that path.
    When source is a path or string, reads YAML from that file.
    When source is a mapping, uses it directly.
    The repo_root argument is kept for API stability but is unused when source
    is None.
    Returns a ProjectProfile instance.
    Raises FileNotFoundError when a path does not exist.
    Raises ValueError when YAML content is not a mapping.
    """
    _ = repo_root  # API stability; callers may still pass it

    if source is None:
        return ProjectProfile()

    if isinstance(source, Mapping):
        return ProjectProfile.from_mapping(source)

    path = Path(source)
    if not path.is_file():
        raise FileNotFoundError(f"Project profile not found: {path}")

    import yaml

    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, Mapping):
        raise ValueError(f"Project profile must be a mapping: {path}")
    return ProjectProfile.from_mapping(data)
