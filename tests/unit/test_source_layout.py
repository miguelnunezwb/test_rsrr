"""Unit tests for writing-step folder parsing."""

from __future__ import annotations

import pytest

from rsrs.platform.source_layout import (
    step_number_from_folder,
    step_number_from_source_path,
)


def test_step_number_from_folder_reads_integer() -> None:
    assert step_number_from_folder("step_2_school_infra_policy") == 2
    assert step_number_from_folder("step_3_construction_environment") == 3
    assert step_number_from_folder("step_4_financial_environment") == 4


def test_step_number_from_folder_accepts_a_path() -> None:
    path = "/Volumes/cat/schema/bronze_source_documents/step_2_school_infra_policy"
    assert step_number_from_folder(path) == 2
    assert step_number_from_folder(path + "/") == 2


def test_step_number_from_folder_rejects_bad_names() -> None:
    with pytest.raises(ValueError, match="not a step folder"):
        step_number_from_folder("GN")
    with pytest.raises(ValueError, match="not a step folder"):
        step_number_from_folder("step_policy")


def test_step_number_from_source_path() -> None:
    path = (
        "/Volumes/cat/schema/bronze_source_documents/"
        "step_2_school_infra_policy/GN/file.pdf"
    )
    assert step_number_from_source_path(path) == 2


def test_step_number_from_source_path_rejects_short_paths() -> None:
    with pytest.raises(ValueError, match="does not have a step folder"):
        step_number_from_source_path("file.pdf")
