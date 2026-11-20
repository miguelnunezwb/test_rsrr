"""Parse writing-step numbers from source document folder names.

Source files sit under ``step_N_label/CODE/file``. The helper reads the
integer ``N`` from that folder name.
"""

from __future__ import annotations

import re

STEP_FOLDER_RE = re.compile(r"^step_(\d+)_")


def step_number_from_folder(folder: str) -> int:
    """Return the integer step from a folder name like ``step_2_school_infra_policy``.

    Takes a folder name or a path ending in that folder.
    Raises ``ValueError`` when the name does not match ``step_N_...``.
    """
    name = folder.rstrip("/").rsplit("/", 1)[-1]
    match = STEP_FOLDER_RE.match(name)
    if match is None:
        raise ValueError(
            f"Folder name {folder!r} is not a step folder. "
            "Expected a name like step_2_school_infra_policy."
        )
    return int(match.group(1))


def step_number_from_source_path(path: str) -> int:
    """Return the step number from a source file path.

    The path shape is ``.../step_N_label/CODE/file``.
    The step folder is the grandparent of the file.
    Raises ``ValueError`` when the path is too short or the folder is invalid.
    """
    parts = [part for part in path.replace("\\", "/").split("/") if part]
    if len(parts) < 3:
        raise ValueError(
            f"Source path {path!r} does not have a step folder and country folder."
        )
    return step_number_from_folder(parts[-3])
