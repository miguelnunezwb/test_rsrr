"""Unit tests for fact actor matching against gold_kg_entities."""

from __future__ import annotations

from rsrs.reporting.entities import attach_matches, match_name, unmatched_actors


def _ent(
    eid: str,
    name: str,
    country: str,
    aliases: list[str] | None = None,
) -> dict:
    return {
        "entity_id": eid,
        "canonical_name": name,
        "aliases": aliases or [],
        "country": country,
        "entity_type": "institution",
    }


def test_match_canonical_name() -> None:
    entities = [_ent("e1", "Ministère de l'Éducation", "ML")]
    result = match_name("Ministère de l'Éducation", entities, "ML")
    assert result.entity_id == "e1"
    assert result.reason == "matched"
    assert result.surface_name == "Ministère de l'Éducation"


def test_match_alias() -> None:
    entities = [_ent("e1", "Ministère de l'Éducation", "ML", aliases=["MEN"])]
    result = match_name("MEN", entities, "ML")
    assert result.entity_id == "e1"
    assert result.reason == "matched"


def test_ambiguous_match_stays_unmatched() -> None:
    entities = [
        _ent("e1", "Direction des Études", "ML"),
        _ent("e2", "Cellule des Études", "ML", aliases=["Direction des Études"]),
    ]
    result = match_name("Direction des Études", entities, "ML")
    assert result.entity_id is None
    assert result.reason == "ambiguous"
    assert set(result.candidate_ids) == {"e1", "e2"}


def test_no_match_stays_unmatched() -> None:
    entities = [_ent("e1", "Ministère de l'Éducation", "ML")]
    result = match_name("Direction inconnue", entities, "ML")
    assert result.entity_id is None
    assert result.reason == "unmatched"
    assert result.candidate_ids == ()


def test_other_country_does_not_count() -> None:
    entities = [
        _ent("bf1", "Ministère de l'Éducation", "BF"),
        _ent("ml1", "Ministère de la Santé", "ML"),
    ]
    result = match_name("Ministère de l'Éducation", entities, "ML")
    assert result.entity_id is None
    assert result.reason == "unmatched"


def test_attach_matches_keeps_surface_name() -> None:
    entities = [_ent("e1", "Ministère de l'Éducation", "ML", aliases=["MEN"])]
    facts = [{"actors": [{"name": "MEN", "level": "National"}]}]
    matches = attach_matches(facts, entities, "ML")
    actor = facts[0]["actors"][0]
    assert matches[0].entity_id == "e1"
    assert actor["name"] == "MEN"
    assert actor["entity_id"] == "e1"
    assert actor["official_name"] == "Ministère de l'Éducation"
    assert unmatched_actors(facts) == []
