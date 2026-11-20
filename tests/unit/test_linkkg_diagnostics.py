"""Unit tests for LINK-KG diagnosis helpers."""

from __future__ import annotations

from pathlib import Path

import pytest

from rsrs.linkkg.diagnostics import (
    chunk_boundary_report,
    debug_dir,
    load_cadde_expected,
    locate_surface_in_chunk,
    offset_error,
    score_entity_recall,
    text_matches_entity,
    write_debug_jsonl,
)
from rsrs.linkkg.pipeline import PILOT_DOCUMENT_ID

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_write_and_load_debug_jsonl(tmp_path: Path) -> None:
    path = write_debug_jsonl(
        "stage_a_raw",
        [{"chunk_id": "c1", "model_json": {"mentions": []}}],
        document_id="doc1",
        repo_root=tmp_path,
    )
    assert path.is_file()
    assert path.parent == debug_dir("doc1", tmp_path)
    text = path.read_text(encoding="utf-8")
    assert '"chunk_id": "c1"' in text


def test_locate_surface_in_chunk_recovers_bad_offsets() -> None:
    chunk = "Vu la Loi N°93-008 du 11 février 1993, modifiée."
    surface = "Loi N°93-008 du 11 février 1993"
    # Wrong model offsets.
    bad_start, bad_end = 0, 5
    found = locate_surface_in_chunk(surface, chunk, hint_start=bad_start)
    assert found is not None
    start, end = found
    assert chunk[start:end] == surface
    err = offset_error(surface, chunk, bad_start, bad_end)
    assert err["in_chunk"] is True
    assert err["surface_matches_model_span"] is False
    assert err["delta_start"] == start - bad_start


def test_locate_surface_handles_curly_apostrophe() -> None:
    chunk = "Cellule d\u2019Appui \u00e0 la D\u00e9centralisation (CAD/DE)."
    surface = "Cellule d'Appui à la Décentralisation (CAD/DE)"
    found = locate_surface_in_chunk(surface, chunk)
    assert found is not None
    start, end = found
    # Normalized equality, not raw equality.
    from rsrs.linkkg.stage_a import normalize_span_text

    assert normalize_span_text(chunk[start:end]) == normalize_span_text(surface)


def test_load_cadde_expected_fixture() -> None:
    data = load_cadde_expected(repo_root=REPO_ROOT)
    assert data["document_id"] == PILOT_DOCUMENT_ID
    entities = data["entities"]
    rels = data["relationships"]
    assert len(entities) >= 20
    assert len(rels) >= 12
    cadde = next(e for e in entities if e["id"] == "cadde")
    assert "(CAD/DE)" in cadde["canonical_name"]
    assert text_matches_entity("CAD/DE", cadde)
    assert text_matches_entity("N°08-224", next(e for e in entities if e["id"] == "decret_08_224"))


def test_seed_and_replay_from_06a_notebook(tmp_path) -> None:
    nb_path = (
        REPO_ROOT
        / "notebooks"
        / "40_linkkg"
        / "06a_extract_entity_mentions.ipynb"
    )
    if not nb_path.is_file():
        return
    from rsrs.linkkg.diagnostics import (
        load_debug_jsonl,
        replay_stage_a_rejects,
        seed_stage_a_raw_from_notebook,
    )
    from rsrs.linkkg.ontology import load_ontology

    # Write into a temporary folder. This test must never overwrite the saved
    # debug files under the real .local_data folder.
    out = seed_stage_a_raw_from_notebook(
        nb_path,
        document_id=PILOT_DOCUMENT_ID,
        repo_root=tmp_path,
    )
    assert out.is_file()
    rows = load_debug_jsonl(
        "stage_a_raw",
        document_id=PILOT_DOCUMENT_ID,
        repo_root=tmp_path,
    )
    if not rows:
        pytest.skip("06a notebook has no saved Stage A outputs to seed from")
    replay = replay_stage_a_rejects(
        rows,
        load_ontology(REPO_ROOT),
        document_text="PRIMATURE\nCAD/DE\nDécret N°08-224",
    )
    assert replay["parsed_total"] >= 1


def test_score_entity_recall_and_boundary() -> None:
    expected = load_cadde_expected(repo_root=REPO_ROOT)
    observed = [
        "CAD/DE",
        "DECRET N°08- 224 /PM-RM Dui 9 AVR 2008",
        "LE PREMIER MINISTRE",
    ]
    score = score_entity_recall(expected, observed)
    assert "cadde" in score["hits"]
    assert "decret_08_224" in score["hits"]
    assert score["recall"] > 0

    chunks = [
        {
            "chunk_id": "c0",
            "chunk_char_start": 0,
            "chunk_text": "dénommée Cellule d’Appui",
        },
        {
            "chunk_id": "c1",
            "chunk_char_start": 100,
            "chunk_text": "d’Appui à la Décentralisation/Déconcentration de l’Education (CAD/DE).",
        },
    ]
    report = chunk_boundary_report(expected, chunks)
    assert isinstance(report, list)
