"""Stage C builds its ledger locally, with no model call."""

from __future__ import annotations

from linkkg_fakes import SUB_BODY, make_entity, mention_row, provenance

from rsrs.linkkg.pipeline import (
    build_gold_entities_from_memory,
    merge_gold_entity_rows,
    resolved_to_row,
)
from rsrs.linkkg.records import MentionMapping
from rsrs.linkkg.stage_c import (
    build_local_ledger,
    build_resolved_chunk,
    usable_ledger,
)

FULL = "Cellule d'Appui à la Décentralisation et à la Déconcentration de l'Éducation"


def _mapping(mention_id: str, entity_id: str | None, status: str = "mapped") -> MentionMapping:
    return MentionMapping(
        mention_id=mention_id,
        status=status,
        confidence=0.9,
        evidence_basis="rule",
        memory_version="v1",
        provenance=provenance(),
        canonical_entity_id=entity_id,
    )


def test_each_mention_uses_its_own_offsets_and_the_final_name() -> None:
    text = "Le CADDE planifie. Plus tard, le CADDE rend compte."
    m1 = mention_row("m1", "CADDE", text, occurrence=0)
    m2 = mention_row("m2", "CADDE", text, occurrence=1)
    entity = make_entity("e1", FULL)
    led = build_local_ledger(
        [m1, m2], [_mapping("m1", "e1"), _mapping("m2", "e1")], {"e1": entity}, text
    )
    assert [r.original_start for r in led.ledger] == [m1["char_start"], m2["char_start"]]
    assert all(r.replacement_text == FULL for r in led.ledger)
    resolved = build_resolved_chunk(
        chunk_id="c1",
        original_text=text,
        ledger=led.ledger,
        mappings=[_mapping("m1", "e1"), _mapping("m2", "e1")],
        unresolved_mention_ids=led.unresolved_mention_ids,
        provenance=provenance(),
        resolved_version="r1",
    )
    assert resolved.fidelity_ok
    assert resolved.resolved_text.count(FULL) == 2
    assert text == "Le CADDE planifie. Plus tard, le CADDE rend compte."


def test_skips_unresolved_controlled_and_unchanged_names() -> None:
    text = "La Direction et le CADDE et Planification et le Ministère de l'Éducation."
    rows = [
        mention_row("m1", "La Direction", text),
        mention_row("m2", "CADDE", text),
        mention_row("m3", "Planification", text),
        mention_row("m4", "Ministère de l'Éducation", text),
    ]
    concept = make_entity("k1", "Planning")
    concept = concept.__class__(**{**concept.__dict__, "node_origin": "controlled_ontology"})
    same = make_entity("e2", "Ministère de l'Éducation")
    full = make_entity("e1", FULL)
    maps = [
        _mapping("m1", None, "unresolved"),
        _mapping("m2", "e1"),
        _mapping("m3", "k1"),
        _mapping("m4", "e2"),
    ]
    led = build_local_ledger(rows, maps, {"e1": full, "k1": concept, "e2": same}, text)
    assert [r.original_surface for r in led.ledger] == ["CADDE"]
    reasons = dict(led.skipped)
    assert reasons["m1"] == "unresolved"
    assert "controlled" in reasons["m3"]
    assert reasons["m4"] == "name unchanged"
    assert led.unresolved_mention_ids == ("m1",)


def test_article_in_the_surface_is_kept() -> None:
    text = "Voir la Cellule pour le suivi."
    m = mention_row("m1", "la Cellule", text)
    led = build_local_ledger([m], [_mapping("m1", "e1")], {"e1": make_entity("e1", "Cellule d'Appui")}, text)
    assert led.ledger[0].replacement_text == "la Cellule d'Appui"


def test_bad_span_is_skipped_and_failed_row_gives_original_text() -> None:
    text = "Le CADDE planifie."
    m = mention_row("m1", "CADDE", text)
    m["char_start"] += 1
    m["char_end"] += 1
    led = build_local_ledger([m], [_mapping("m1", "e1")], {"e1": make_entity("e1", FULL)}, text)
    assert led.ledger == ()
    assert dict(led.skipped)["m1"] == "span does not match chunk text"

    # A failed fidelity check keeps the original text and yields no ledger.
    from rsrs.linkkg.records import Replacement

    bad = Replacement(0, 2, "XX", "e1", FULL, FULL)
    resolved = build_resolved_chunk(
        chunk_id="c1",
        original_text=text,
        ledger=[bad],
        mappings=[_mapping("m1", "e1")],
        unresolved_mention_ids=(),
        provenance=provenance(),
        resolved_version="r1",
    )
    row = resolved_to_row(resolved, document_id="d1")
    assert row["fidelity_ok"] is False
    assert usable_ledger(row) == ([], text)


def test_usable_ledger_returns_stored_ledger_when_ok() -> None:
    row = {"fidelity_ok": True, "resolved_text": "abc", "ledger_json": '[{"original_start": 0}]'}
    ledger, text = usable_ledger(row)
    assert ledger == [{"original_start": 0}] and text == "abc"


# --- identity publish ---------------------------------------------------------


def _memory_row(doc: str, entities: list[dict], created: int) -> dict:
    import json
    from datetime import datetime, timezone

    return {
        "document_id": doc,
        "entity_category": "1. Institutional Actor",
        "memory_version": f"v{created}",
        "entities_json": json.dumps(entities),
        "created_at": datetime(2026, 1, 1, 0, 0, created, tzinfo=timezone.utc),
    }


def _item(eid: str, name: str, chunks: list[str]) -> dict:
    return {
        "entity_id": eid,
        "canonical_name": name,
        "entity_category": "1. Institutional Actor",
        "entity_sub_category": SUB_BODY,
        "processing_mode": "identity",
        "aliases": ["CADDE"],
        "source_chunk_ids": chunks,
    }


def test_gold_entities_come_from_final_memory_with_mapped_chunks() -> None:
    memory = [
        _memory_row("d1", [_item("e1", "Old name", ["c0"])], 1),
        _memory_row("d1", [_item("e1", FULL, []), _item("e2", "Ministère", [])], 2),
    ]
    mappings = [
        {"mention_id": "m1", "status": "mapped", "canonical_entity_id": "e1", "chunk_id": "c1", "document_id": "d1", "entity_category": "1. Institutional Actor"},
        {"mention_id": "m2", "status": "mapped", "canonical_entity_id": "e1", "chunk_id": "c2", "document_id": "d1", "entity_category": "1. Institutional Actor"},
    ]
    mentions = [
        {"mention_id": "m1", "surface_text": "CADDE", "char_start": 3, "char_end": 8, "chunk_id": "c1", "country": "ML"},
        {"mention_id": "m2", "surface_text": "CAD/DE", "char_start": 1, "char_end": 7, "chunk_id": "c2", "country": "ML"},
    ]
    ents, links = build_gold_entities_from_memory(memory, mappings, mentions)
    by_id = {e["entity_id"]: e for e in ents}
    assert by_id["e1"]["canonical_name"] == FULL
    assert by_id["e1"]["source_chunk_ids"] == ["c1", "c2"]
    # An entity with no relationships and no mapped mention is still published.
    assert "e2" in by_id
    assert {link["mention_id"] for link in links} == {"m1", "m2"}


def test_publish_merge_keeps_other_documents_chunks() -> None:
    existing = [
        {"entity_id": "e1", "canonical_name": "X", "source_chunk_ids": ["a1", "b1"], "aliases": ["X"], "created_at": "t0"},
        {"entity_id": "e9", "canonical_name": "Gone", "source_chunk_ids": ["a2"], "aliases": []},
        {"entity_id": "e8", "canonical_name": "Used", "source_chunk_ids": ["a3"], "aliases": []},
    ]
    new = [{"entity_id": "e1", "canonical_name": "X2", "source_chunk_ids": ["a1"], "aliases": ["X2"], "created_at": "t1"}]
    delete_ids, rows = merge_gold_entity_rows(
        existing, new, ["a1", "a2", "a3"], protected_ids={"e8"}
    )
    by_id = {r["entity_id"]: r for r in rows}
    assert by_id["e1"]["source_chunk_ids"] == ["b1", "a1"]
    assert by_id["e1"]["aliases"] == ["X", "X2"]
    assert "e9" in delete_ids and "e9" not in by_id
    assert by_id["e8"]["source_chunk_ids"] == []
