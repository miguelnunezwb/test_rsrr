"""Resolve a Databricks CLI profile for the project workspace.

Picks a named login from ``~/.databrickscfg`` whose host matches
``databricks.yml``. Callers can still pass an explicit profile name.
"""

from __future__ import annotations

import configparser
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

import yaml

from rsrs.platform.runtime import find_repo_root

_SETTINGS_SECTION = "__settings__"
_DEFAULT_CONFIG_NAME = ".databrickscfg"


@dataclass(frozen=True)
class ResolvedDatabricksProfile:
    """A CLI profile name and why it was chosen.

    ``name`` is None when the Databricks runtime should use its own identity.
    ``source`` is a short label such as ``explicit`` or ``host match``.
    """

    name: str | None
    source: str


def normalize_host(host: str) -> str:
    """Return a comparable workspace host.

    Strips whitespace and a trailing slash. Lowercases the value.
    Adds ``https://`` when the scheme is missing.
    """
    value = host.strip().rstrip("/").lower()
    if value.startswith("https://"):
        return value
    if value.startswith("http://"):
        return "https://" + value[len("http://") :]
    return "https://" + value


def bundle_workspace_host(repo_root: Path | str | None = None) -> str | None:
    """Return the default target host from ``databricks.yml``.

    Takes an optional repo root. Finds the repo root when omitted.
    Returns None when the file or host is missing.
    """
    root = Path(repo_root) if repo_root is not None else find_repo_root()
    path = root / "databricks.yml"
    if not path.is_file():
        return None

    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    targets = raw.get("targets") or {}
    if not isinstance(targets, dict) or not targets:
        return None

    default_name = next(
        (
            name
            for name, target in targets.items()
            if isinstance(target, dict) and target.get("default")
        ),
        None,
    )
    if default_name is None:
        default_name = "dev" if "dev" in targets else next(iter(targets))

    target = targets.get(default_name) or {}
    if not isinstance(target, dict):
        return None
    host = (target.get("workspace") or {}).get("host")
    if not host:
        return None
    return str(host).strip()


def _config_path(config_file: Path | str | None, environ: Mapping[str, str]) -> Path:
    if config_file is not None:
        return Path(config_file)
    env_path = environ.get("DATABRICKS_CONFIG_FILE")
    if env_path:
        return Path(env_path)
    return Path.home() / _DEFAULT_CONFIG_NAME


def _read_profiles(config_path: Path) -> tuple[dict[str, str], str | None]:
    """Return host by profile name, plus the CLI default profile if set."""
    parser = configparser.ConfigParser(interpolation=None)
    if not config_path.is_file():
        return {}, None
    parser.read(config_path, encoding="utf-8")

    hosts: dict[str, str] = {}
    for section in parser.sections():
        if section == _SETTINGS_SECTION:
            continue
        host = parser.get(section, "host", fallback="").strip()
        if host:
            hosts[section] = host

    default_host = parser.get("DEFAULT", "host", fallback="").strip()
    if default_host:
        hosts.setdefault("DEFAULT", default_host)

    default_profile = None
    if parser.has_section(_SETTINGS_SECTION):
        default_profile = parser.get(
            _SETTINGS_SECTION, "default_profile", fallback=""
        ).strip() or None
    return hosts, default_profile


def _profile_host(hosts: Mapping[str, str], name: str) -> str | None:
    host = hosts.get(name)
    return host if host else None


def _require_host_match(
    name: str,
    hosts: Mapping[str, str],
    expected_host: str | None,
) -> None:
    if not expected_host:
        return
    actual = _profile_host(hosts, name)
    if actual is None:
        raise ValueError(
            f"Databricks profile {name!r} is missing or has no host in "
            f"{_DEFAULT_CONFIG_NAME}."
        )
    if normalize_host(actual) != normalize_host(expected_host):
        raise ValueError(
            f"Databricks profile {name!r} points at {actual}, not "
            f"{expected_host}. Log in to that host or pick another profile."
        )


def _login_hint(host: str | None) -> str:
    if not host:
        return "Run `databricks auth login --profile <your-name>`."
    return (
        "Run `databricks auth login --host "
        f"{host} --profile <your-name>`."
    )


def resolve_databricks_profile(
    *,
    repo_root: Path | str | None = None,
    explicit: str | None = None,
    environ: Mapping[str, str] | None = None,
    config_file: Path | str | None = None,
) -> ResolvedDatabricksProfile:
    """Pick a CLI profile for this project's workspace host.

    Uses ``explicit`` when it is a non-empty name.
    Then uses ``DATABRICKS_CONFIG_PROFILE``.
    Then uses the CLI default profile when its host matches.
    Then uses the first profile whose host matches ``databricks.yml``.
    On Databricks runtime, returns no profile name.
    Raises ValueError when a named profile points at the wrong host.
    Raises LookupError when no matching local profile exists.
    """
    env = environ if environ is not None else os.environ
    if env.get("DATABRICKS_RUNTIME_VERSION"):
        return ResolvedDatabricksProfile(name=None, source="databricks runtime")

    root = Path(repo_root) if repo_root is not None else find_repo_root()
    expected_host = bundle_workspace_host(root)
    hosts, default_profile = _read_profiles(_config_path(config_file, env))

    explicit_name = (explicit or "").strip() or None
    if explicit_name:
        _require_host_match(explicit_name, hosts, expected_host)
        return ResolvedDatabricksProfile(name=explicit_name, source="explicit")

    env_name = (env.get("DATABRICKS_CONFIG_PROFILE") or "").strip() or None
    if env_name:
        _require_host_match(env_name, hosts, expected_host)
        return ResolvedDatabricksProfile(
            name=env_name, source="DATABRICKS_CONFIG_PROFILE"
        )

    if default_profile:
        actual = _profile_host(hosts, default_profile)
        if actual and (
            not expected_host
            or normalize_host(actual) == normalize_host(expected_host)
        ):
            return ResolvedDatabricksProfile(
                name=default_profile, source="CLI default"
            )

    if expected_host:
        expected = normalize_host(expected_host)
        for name, host in hosts.items():
            if normalize_host(host) == expected:
                return ResolvedDatabricksProfile(name=name, source="host match")

    raise LookupError(
        "No Databricks CLI profile matches this project's workspace. "
        + _login_hint(expected_host)
    )
