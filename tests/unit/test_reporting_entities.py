"""Unit tests for fact actor matching against gold_kg_entities."""

from __future__ import annotations

from rsrs.reporting.entities import (
    attach_matches,
    display_name,
    match_name,
    match_rule_counts,
    unmatched_actors,
)


def _ent(
    eid: str,
    name: str,
    country: str,
    aliases: list[str] | None = None,
    entity_type: str = "institution",
    chunks: list[str] | None = None,
) -> dict:
    return {
        "entity_id": eid,
        "canonical_name": name,
        "aliases": aliases or [],
        "country": country,
        "entity_type": entity_type,
        "source_chunk_ids": chunks or [],
    }


def test_match_canonical_name() -> None:
    entities = [_ent("e1", "Ministère de l'Éducation", "ML")]
    result = match_name("Ministère de l'Éducation", entities, "ML")
    assert result.entity_id == "e1"
    assert result.reason == "matched"
    assert result.rule == "unique"
    assert result.surface_name == "Ministère de l'Éducation"


def test_match_alias() -> None:
    entities = [_ent("e1", "Ministère de l'Éducation", "ML", aliases=["MEN"])]
    result = match_name("MEN", entities, "ML")
    assert result.entity_id == "e1"
    assert result.reason == "matched"
    assert result.rule == "unique"


def test_no_match_stays_unmatched() -> None:
    entities = [_ent("e1", "Ministère de l'Éducation", "ML")]
    result = match_name("Direction inconnue", entities, "ML")
    assert result.entity_id is None
    assert result.reason == "unmatched"
    assert result.candidate_ids == ()
    assert result.rule == ""


def test_other_country_does_not_count() -> None:
    entities = [
        _ent("bf1", "Ministère de l'Éducation", "BF"),
        _ent("ml1", "Ministère de la Santé", "ML"),
    ]
    result = match_name("Ministère de l'Éducation", entities, "ML")
    assert result.entity_id is None
    assert result.reason == "unmatched"


def test_prodeg_prefers_institutional_actor() -> None:
    entities = [
        _ent(
            "p_actor",
            "ProDEG",
            "GN",
            entity_type="1. Institutional Actor",
            chunks=["c1"],
        ),
        _ent(
            "p_prog",
            "ProDEG",
            "GN",
            entity_type="3. Program / Project",
            chunks=["c2", "c3"],
        ),
        _ent(
            "p_inst",
            "ProDEG",
            "GN",
            entity_type="2. Governing Instrument",
            chunks=["c4"],
        ),
    ]
    result = match_name("ProDEG", entities, "GN")
    assert result.entity_id == "p_actor"
    assert result.reason == "matched"
    assert result.rule == "type"
    assert set(result.candidate_ids) == {"p_actor", "p_prog", "p_inst"}


def test_fgh_chunk_mention_picks_french_entity() -> None:
    french = _ent(
        "fgh_fr",
        "Fonds de Garantie Hypothécaire",
        "GN",
        aliases=["FGH"],
        entity_type="1. Institutional Actor",
        chunks=["fr1"],
    )
    english = _ent(
        "fgh_en",
        "The Mortgage Guarantee Fund",
        "GN",
        aliases=["FGH"],
        entity_type="1. Institutional Actor",
        chunks=["en1"],
    )
    mentions = {"chunk_fr": {"fgh_fr"}}
    result = match_name(
        "FGH",
        [french, english],
        "GN",
        mentions_by_chunk=mentions,
        chunk_id="chunk_fr",
    )
    assert result.entity_id == "fgh_fr"
    assert result.rule == "chunk_mention"
    assert result.reason == "matched"


def test_mena_pair_merge_keeps_long_name() -> None:
    long = _ent(
        "mena_long",
        "Ministère de\nl'Education Nationale et de l'Alphabétisation",
        "GN",
        aliases=["MENA"],
        entity_type="1. Institutional Actor",
        chunks=["a1", "a2", "a3", "a4", "a5", "a6", "a7", "a8"],
    )
    short = _ent(
        "mena_short",
        "MENA",
        "GN",
        entity_type="1. Institutional Actor",
        chunks=["b1", "b2", "b3", "b4"],
    )
    result = match_name("MENA", [long, short], "GN")
    assert result.entity_id == "mena_long"
    assert result.rule == "pair_merge"
    assert result.merged_ids == ("mena_short",)
    facts = [{"actors": [{"name": "MENA"}]}]
    attach_matches(facts, [long, short], "GN")
    actor = facts[0]["actors"][0]
    assert "\n" not in actor["official_name"]
    assert actor["official_name"].startswith("Ministère de")
    assert actor["match_rule"] == "pair_merge"
    assert actor["merged_entity_ids"] == ["mena_short"]


def test_collectivites_singular_plural_merge() -> None:
    singular = _ent(
        "ct_s",
        "collectivité territoriale",
        "GN",
        aliases=["collectivités territoriales"],
        entity_type="1. Institutional Actor",
        chunks=["a1", "a2", "a3", "a4"],
    )
    plural = _ent(
        "ct_p",
        "collectivités territoriales",
        "GN",
        entity_type="1. Institutional Actor",
        chunks=["b1"],
    )
    result = match_name("collectivités territoriales", [singular, plural], "GN")
    assert result.entity_id == "ct_s"
    assert result.rule == "pair_merge"
    assert result.merged_ids == ("ct_p",)


def test_dep_shared_acronym_does_not_merge() -> None:
    dep_men = _ent(
        "dep1",
        "DEP du MEN",
        "GN",
        aliases=["DEP"],
        entity_type="1. Institutional Actor",
        chunks=["a1", "a2", "a3"],
    )
    dep_all = _ent(
        "dep2",
        "DEP des ministères",
        "GN",
        aliases=["DEP"],
        entity_type="1. Institutional Actor",
        chunks=["b1"],
    )
    result = match_name("DEP", [dep_men, dep_all], "GN")
    assert result.entity_id == "dep1"
    assert result.reason == "tie_break_most_chunks"
    assert result.rule == "most_chunks"
    assert result.merged_ids == ()


def test_alias_overlap_pair_merges() -> None:
    entities = [
        _ent("e1", "Direction des Études", "ML", chunks=["c1", "c2"]),
        _ent(
            "e2",
            "Cellule des Études",
            "ML",
            aliases=["Direction des Études"],
            chunks=["c3"],
        ),
    ]
    result = match_name("Direction des Études", entities, "ML")
    assert result.entity_id == "e1"
    assert result.rule == "pair_merge"


def test_attach_matches_keeps_surface_name() -> None:
    entities = [_ent("e1", "Ministère de l'Éducation", "ML", aliases=["MEN"])]
    facts = [{"actors": [{"name": "MEN", "level": "National"}]}]
    matches = attach_matches(facts, entities, "ML")
    actor = facts[0]["actors"][0]
    assert matches[0].entity_id == "e1"
    assert actor["name"] == "MEN"
    assert actor["entity_id"] == "e1"
    assert actor["official_name"] == "Ministère de l'Éducation"
    assert actor["match_rule"] == "unique"
    assert unmatched_actors(facts) == []


def test_attach_matches_uses_fact_chunk_id() -> None:
    french = _ent(
        "fgh_fr",
        "Fonds de Garantie Hypothécaire",
        "GN",
        aliases=["FGH"],
        entity_type="1. Institutional Actor",
        chunks=["fr1"],
    )
    english = _ent(
        "fgh_en",
        "The Mortgage Guarantee Fund",
        "GN",
        aliases=["FGH"],
        entity_type="1. Institutional Actor",
        chunks=["en1"],
    )
    facts = [{"source": {"chunk_id": "chunk_fr"}, "actors": [{"name": "FGH"}]}]
    matches = attach_matches(
        facts,
        [french, english],
        "GN",
        mentions_by_chunk={"chunk_fr": {"fgh_fr"}},
    )
    assert matches[0].rule == "chunk_mention"
    assert facts[0]["actors"][0]["entity_id"] == "fgh_fr"


def test_match_rule_counts() -> None:
    entities = [
        _ent("e1", "Ministère", "ML"),
        _ent(
            "p_actor",
            "ProDEG",
            "GN",
            entity_type="1. Institutional Actor",
            chunks=["c1"],
        ),
        _ent(
            "p_prog",
            "ProDEG",
            "GN",
            entity_type="3. Program / Project",
            chunks=["c2"],
        ),
    ]
    matches = [
        match_name("Ministère", entities, "ML"),
        match_name("ProDEG", entities, "GN"),
        match_name("Unknown", entities, "ML"),
    ]
    counts = match_rule_counts(matches)
    assert counts["unique"] == 1
    assert counts["type"] == 1
    assert counts["chunk_mention"] == 0
    assert counts["pair_merge"] == 0
    assert counts["most_chunks"] == 0


def test_display_name_collapses_line_breaks() -> None:
    assert display_name("Ministère de\nl'Education") == "Ministère de l'Education"
