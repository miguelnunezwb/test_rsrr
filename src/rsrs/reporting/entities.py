"""Match a fact actor name to one gold_kg_entities row.

A match uses canonical_name and each alias. It stays inside one country.
A unique hit returns that entity_id. Two hits stay unmatched.
The fact keeps its surface name.
"""

from __future__ import annotations

import ast
import unicodedata
from dataclasses import dataclass
from typing import Any, Mapping, Sequence


@dataclass(frozen=True)
class ActorMatch:
    """Result of matching one fact actor name to graph entities."""

    surface_name: str
    entity_id: str | None
    candidate_ids: tuple[str, ...]
    reason: str


def normalize_name(name: str) -> str:
    """Return a stable key for one actor name.

    Takes a surface name, canonical name, or alias.
    Folds case, applies NFC, and collapses whitespace.
    """
    text = unicodedata.normalize("NFC", name or "")
    return " ".join(text.casefold().split())


def _country_key(value: Any) -> str:
    return str(value or "").strip().upper()


def _aliases(entity: Mapping[str, Any]) -> list[str]:
    raw = entity.get("aliases")
    if raw is None:
        return []
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return []
        if text.startswith("["):
            try:
                parsed = ast.literal_eval(text)
            except (SyntaxError, ValueError):
                return [text]
            if isinstance(parsed, (list, tuple)):
                return [str(x).strip() for x in parsed if str(x).strip()]
        return [text]
    if isinstance(raw, (list, tuple)):
        return [str(x).strip() for x in raw if str(x).strip()]
    text = str(raw).strip()
    return [text] if text else []


def _name_keys(entity: Mapping[str, Any]) -> set[str]:
    keys: set[str] = set()
    canonical = normalize_name(str(entity.get("canonical_name") or ""))
    if canonical:
        keys.add(canonical)
    for alias in _aliases(entity):
        key = normalize_name(alias)
        if key:
            keys.add(key)
    return keys


def match_name(
    name: str,
    entities: Sequence[Mapping[str, Any]],
    country: str,
) -> ActorMatch:
    """Match one fact actor name to gold_kg_entities rows.

    Takes the surface name, entity rows, and the section country.
    Returns an ActorMatch. A unique hit sets entity_id. Two hits leave
    entity_id empty and list both ids. A miss also leaves entity_id empty.
    """
    surface = (name or "").strip()
    key = normalize_name(surface)
    if not key:
        return ActorMatch(
            surface_name=surface,
            entity_id=None,
            candidate_ids=(),
            reason="empty",
        )

    wanted = _country_key(country)
    hits: list[str] = []
    seen: set[str] = set()
    for ent in entities:
        if _country_key(ent.get("country")) != wanted:
            continue
        eid = str(ent.get("entity_id") or "").strip()
        if not eid or eid in seen:
            continue
        if key not in _name_keys(ent):
            continue
        seen.add(eid)
        hits.append(eid)

    if len(hits) == 1:
        return ActorMatch(
            surface_name=surface,
            entity_id=hits[0],
            candidate_ids=tuple(hits),
            reason="matched",
        )
    if len(hits) > 1:
        return ActorMatch(
            surface_name=surface,
            entity_id=None,
            candidate_ids=tuple(hits),
            reason="ambiguous",
        )
    return ActorMatch(
        surface_name=surface,
        entity_id=None,
        candidate_ids=(),
        reason="unmatched",
    )


def _entity_by_id(
    entities: Sequence[Mapping[str, Any]],
) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for ent in entities:
        eid = str(ent.get("entity_id") or "").strip()
        if eid and eid not in out:
            out[eid] = ent
    return out


def attach_matches(
    facts: Sequence[dict[str, Any]],
    entities: Sequence[Mapping[str, Any]],
    country: str,
) -> list[ActorMatch]:
    """Store entity_id on each fact actor when the match is unique.

    Takes fact dicts, graph entity rows, and the section country.
    Keeps the fact surface name. Sets official_name from canonical_name
    on a unique hit. Returns one ActorMatch per actor.
    """
    by_id = _entity_by_id(entities)
    matches: list[ActorMatch] = []
    for fact in facts:
        actors = fact.get("actors") or []
        updated: list[dict[str, Any]] = []
        for actor in actors:
            if not isinstance(actor, dict):
                continue
            row = dict(actor)
            result = match_name(str(row.get("name") or ""), entities, country)
            matches.append(result)
            row.pop("match_candidate_ids", None)
            if result.entity_id:
                ent = by_id.get(result.entity_id, {})
                row["entity_id"] = result.entity_id
                row["official_name"] = str(ent.get("canonical_name") or "")
                graph_type = str(ent.get("entity_type") or "").strip()
                if graph_type:
                    row["actor_type"] = graph_type
            else:
                row.pop("entity_id", None)
                row.pop("official_name", None)
                if result.candidate_ids:
                    row["match_candidate_ids"] = list(result.candidate_ids)
            updated.append(row)
        fact["actors"] = updated
    return matches


def unmatched_actors(facts: Sequence[Mapping[str, Any]]) -> list[ActorMatch]:
    """Return fact actors that have no unique entity_id.

    Takes facts after attach_matches. Each result keeps the surface name
    and any ambiguous candidate ids. These names get no table row.
    """
    out: list[ActorMatch] = []
    seen: set[tuple[str, tuple[str, ...]]] = set()
    for fact in facts:
        for actor in fact.get("actors") or []:
            if not isinstance(actor, Mapping):
                continue
            eid = str(actor.get("entity_id") or "").strip()
            if eid:
                continue
            surface = str(actor.get("name") or "").strip()
            candidates = tuple(
                str(x).strip()
                for x in (actor.get("match_candidate_ids") or [])
                if str(x).strip()
            )
            key = (normalize_name(surface), candidates)
            if key in seen:
                continue
            seen.add(key)
            reason = "ambiguous" if candidates else "unmatched"
            out.append(
                ActorMatch(
                    surface_name=surface,
                    entity_id=None,
                    candidate_ids=candidates,
                    reason=reason,
                )
            )
    return out
