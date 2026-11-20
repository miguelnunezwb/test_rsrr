"""Unit tests for Databricks CLI profile resolution."""

from __future__ import annotations

from pathlib import Path

import pytest

from rsrs.platform.auth import (
    bundle_workspace_host,
    normalize_host,
    resolve_databricks_profile,
)


def _write_bundle(root: Path, host: str) -> None:
    (root / "databricks.yml").write_text(
        "\n".join(
            [
                "bundle:",
                "  name: rsrs-parse-demo-databricks",
                "targets:",
                "  dev:",
                "    mode: development",
                "    default: true",
                "    workspace:",
                f"      host: {host}",
                "",
            ]
        ),
        encoding="utf-8",
    )


def _write_cfg(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")


def test_normalize_host_strips_slash_and_scheme() -> None:
    assert (
        normalize_host("https://adb-1.azuredatabricks.net/")
        == "https://adb-1.azuredatabricks.net"
    )
    assert (
        normalize_host("ADB-1.azuredatabricks.net")
        == "https://adb-1.azuredatabricks.net"
    )


def test_bundle_workspace_host_reads_default_target(tmp_path: Path) -> None:
    host = "https://adb-8552758251265347.7.azuredatabricks.net"
    _write_bundle(tmp_path, host)
    assert bundle_workspace_host(tmp_path) == host


def test_explicit_profile_wins(tmp_path: Path) -> None:
    host = "https://adb-work.azuredatabricks.net"
    _write_bundle(tmp_path, host)
    cfg = tmp_path / "cfg"
    _write_cfg(
        cfg,
        "\n".join(
            [
                "[work]",
                f"host = {host}",
                "[personal]",
                "host = https://adb-personal.azuredatabricks.net",
                "",
            ]
        ),
    )
    resolved = resolve_databricks_profile(
        repo_root=tmp_path,
        explicit="work",
        environ={},
        config_file=cfg,
    )
    assert resolved.name == "work"
    assert resolved.source == "explicit"


def test_env_profile_used_when_explicit_missing(tmp_path: Path) -> None:
    host = "https://adb-work.azuredatabricks.net"
    _write_bundle(tmp_path, host)
    cfg = tmp_path / "cfg"
    _write_cfg(cfg, f"[from-env]\nhost = {host}\n")
    resolved = resolve_databricks_profile(
        repo_root=tmp_path,
        explicit=None,
        environ={"DATABRICKS_CONFIG_PROFILE": "from-env"},
        config_file=cfg,
    )
    assert resolved.name == "from-env"
    assert resolved.source == "DATABRICKS_CONFIG_PROFILE"


def test_cli_default_used_when_host_matches(tmp_path: Path) -> None:
    host = "https://adb-work.azuredatabricks.net"
    _write_bundle(tmp_path, host)
    cfg = tmp_path / "cfg"
    _write_cfg(
        cfg,
        "\n".join(
            [
                "[__settings__]",
                "default_profile = work",
                "[work]",
                f"host = {host}",
                "[personal]",
                "host = https://adb-personal.azuredatabricks.net",
                "",
            ]
        ),
    )
    resolved = resolve_databricks_profile(
        repo_root=tmp_path,
        explicit=None,
        environ={},
        config_file=cfg,
    )
    assert resolved.name == "work"
    assert resolved.source == "CLI default"


def test_host_match_skips_wrong_cli_default(tmp_path: Path) -> None:
    host = "https://adb-work.azuredatabricks.net"
    _write_bundle(tmp_path, host)
    cfg = tmp_path / "cfg"
    _write_cfg(
        cfg,
        "\n".join(
            [
                "[__settings__]",
                "default_profile = personal",
                "[personal]",
                "host = https://adb-personal.azuredatabricks.net",
                "[work]",
                f"host = {host}",
                "",
            ]
        ),
    )
    resolved = resolve_databricks_profile(
        repo_root=tmp_path,
        explicit=None,
        environ={},
        config_file=cfg,
    )
    assert resolved.name == "work"
    assert resolved.source == "host match"


def test_wrong_host_raises(tmp_path: Path) -> None:
    _write_bundle(tmp_path, "https://adb-work.azuredatabricks.net")
    cfg = tmp_path / "cfg"
    _write_cfg(
        cfg,
        "[personal]\nhost = https://adb-personal.azuredatabricks.net\n",
    )
    with pytest.raises(ValueError, match="points at"):
        resolve_databricks_profile(
            repo_root=tmp_path,
            explicit="personal",
            environ={},
            config_file=cfg,
        )


def test_missing_profile_raises_login_hint(tmp_path: Path) -> None:
    host = "https://adb-work.azuredatabricks.net"
    _write_bundle(tmp_path, host)
    cfg = tmp_path / "cfg"
    _write_cfg(cfg, "[other]\nhost = https://elsewhere.azuredatabricks.net\n")
    with pytest.raises(LookupError, match="databricks auth login"):
        resolve_databricks_profile(
            repo_root=tmp_path,
            explicit=None,
            environ={},
            config_file=cfg,
        )


def test_databricks_runtime_skips_local_profile(tmp_path: Path) -> None:
    resolved = resolve_databricks_profile(
        repo_root=tmp_path,
        explicit="ignored",
        environ={"DATABRICKS_RUNTIME_VERSION": "17.3"},
        config_file=tmp_path / "missing",
    )
    assert resolved.name is None
    assert resolved.source == "databricks runtime"
