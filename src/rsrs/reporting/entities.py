"""Match a fact actor name to one gold_kg_entities row.

A match uses canonical_name and each alias. It stays inside one country.
A unique hit returns that entity_id. Several hits are resolved in order:
actor type, the fact's source chunk, a safe pair merge, then most chunks.
The fact keeps its surface name.
"""

from __future__ import annotations

import ast
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence


ACTOR_TYPE_PREFIX = "1."

RULE_UNIQUE = "unique"
RULE_TYPE = "type"
RULE_CHUNK_MENTION = "chunk_mention"
RULE_PAIR_MERGE = "pair_merge"
RULE_MOST_CHUNKS = "most_chunks"


@dataclass(frozen=True)
class ActorMatch:
    """Result of matching one fact actor name to graph entities."""

    surface_name: str
    entity_id: str | None
    candidate_ids: tuple[str, ...]
    reason: str
    rule: str = ""
    merged_ids: tuple[str, ...] = field(default_factory=tuple)


def normalize_name(name: str) -> str:
    """Return a stable key for one actor name.

    Takes a surface name, canonical name, or alias.
    Folds case, applies NFC, and collapses whitespace.
    """
    text = unicodedata.normalize("NFC", name or "")
    return " ".join(text.casefold().split())


def display_name(name: str) -> str:
    """Return a printable name with line breaks collapsed to spaces.

    Takes a canonical_name from gold_kg_entities. Keeps case and accents.
    """
    text = unicodedata.normalize("NFC", name or "")
    return " ".join(text.split())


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


def _is_actor_type(entity: Mapping[str, Any]) -> bool:
    return str(entity.get("entity_type") or "").strip().startswith(ACTOR_TYPE_PREFIX)


def _source_chunk_ids(entity: Mapping[str, Any]) -> list[str]:
    raw = entity.get("source_chunk_ids")
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        return [str(x).strip() for x in raw if str(x or "").strip()]
    text = str(raw).strip()
    if not text:
        return []
    if text.startswith("[") and text.endswith("]"):
        try:
            parsed = ast.literal_eval(text)
        except (SyntaxError, ValueError):
            inner = text[1:-1]
            return [p.strip().strip("'\"") for p in inner.split(",") if p.strip()]
        if isinstance(parsed, (list, tuple)):
            return [str(x).strip() for x in parsed if str(x or "").strip()]
    return [text]


def _chunk_count(entity: Mapping[str, Any]) -> int:
    return len(_source_chunk_ids(entity))


def _acronym_key(text: str) -> str:
    compact = "".join(ch for ch in (text or "") if ch.isalnum())
    if 2 <= len(compact) <= 12:
        return compact.casefold()
    return ""


def _acronym_keys(entity: Mapping[str, Any]) -> set[str]:
    keys: set[str] = set()
    for text in (str(entity.get("canonical_name") or ""), *_aliases(entity)):
        key = _acronym_key(text)
        if key:
            keys.add(key)
    return keys


def _pick_representative(
    ids: Sequence[str],
    by_id: Mapping[str, Mapping[str, Any]],
) -> str:
    """Return the entity id with the most source chunks, then the smallest id."""
    return min(
        ids,
        key=lambda eid: (-_chunk_count(by_id.get(eid, {})), eid),
    )


def _safe_pair(
    left: Mapping[str, Any],
    right: Mapping[str, Any],
    left_id: str,
    right_id: str,
    chunk_linked: set[str],
) -> bool:
    """Return True when two candidate entities are the same actor.

    True when one canonical name is an alias of the other. Also true when
    both share an acronym alias and the fact's chunk already linked one.
    A shared acronym alone is not enough.
    """
    left_canon = normalize_name(str(left.get("canonical_name") or ""))
    right_canon = normalize_name(str(right.get("canonical_name") or ""))
    left_alias = {normalize_name(x) for x in _aliases(left)}
    right_alias = {normalize_name(x) for x in _aliases(right)}
    if left_canon and left_canon in right_alias:
        return True
    if right_canon and right_canon in left_alias:
        return True
    if _acronym_keys(left) & _acronym_keys(right) and (
        left_id in chunk_linked or right_id in chunk_linked
    ):
        return True
    return False


def _one_connected_group(
    ids: Sequence[str],
    by_id: Mapping[str, Mapping[str, Any]],
    chunk_linked: set[str],
) -> list[str] | None:
    """Return the ids when every pair chain is a safe merge. Else None."""
    items = list(ids)
    n = len(items)
    if n < 2:
        return items if items else None
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri

    for i in range(n):
        for j in range(i + 1, n):
            if _safe_pair(
                by_id.get(items[i], {}),
                by_id.get(items[j], {}),
                items[i],
                items[j],
                chunk_linked,
            ):
                union(i, j)
    roots = {find(i) for i in range(n)}
    if len(roots) == 1:
        return items
    return None


def _hit(
    surface: str,
    entity_id: str | None,
    candidate_ids: Sequence[str],
    reason: str,
    rule: str = "",
    merged_ids: Sequence[str] = (),
) -> ActorMatch:
    return ActorMatch(
        surface_name=surface,
        entity_id=entity_id,
        candidate_ids=tuple(candidate_ids),
        reason=reason,
        rule=rule,
        merged_ids=tuple(merged_ids),
    )


def match_name(
    name: str,
    entities: Sequence[Mapping[str, Any]],
    country: str,
    *,
    mentions_by_chunk: Mapping[str, set[str]] | None = None,
    chunk_id: str = "",
) -> ActorMatch:
    """Match one fact actor name to gold_kg_entities rows.

    Takes the surface name, entity rows, and the section country.
    Optional mentions_by_chunk maps a chunk_id to entity ids from
    gold_kg_entity_mentions. Optional chunk_id is the fact's source chunk.
    Returns an ActorMatch. A unique hit sets entity_id. Several hits go
    through type, chunk mention, pair merge, then most source chunks.
    """
    surface = (name or "").strip()
    key = normalize_name(surface)
    if not key:
        return _hit(surface, None, (), "empty")

    wanted = _country_key(country)
    by_id = _entity_by_id(entities)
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

    if not hits:
        return _hit(surface, None, (), "unmatched")
    if len(hits) == 1:
        return _hit(surface, hits[0], hits, "matched", RULE_UNIQUE)

    remaining = hits
    chunk_linked: set[str] = set()
    if mentions_by_chunk is not None and chunk_id:
        chunk_linked = set(mentions_by_chunk.get(chunk_id) or set())

    actor_hits = [eid for eid in remaining if _is_actor_type(by_id.get(eid, {}))]
    if actor_hits:
        remaining = actor_hits
        if len(remaining) == 1:
            return _hit(surface, remaining[0], hits, "matched", RULE_TYPE)

    if chunk_linked:
        in_chunk = [eid for eid in remaining if eid in chunk_linked]
        if in_chunk:
            remaining = in_chunk
            if len(remaining) == 1:
                return _hit(surface, remaining[0], hits, "matched", RULE_CHUNK_MENTION)

    group = _one_connected_group(remaining, by_id, chunk_linked)
    if group is not None:
        pick = _pick_representative(group, by_id)
        merged = tuple(sorted(eid for eid in group if eid != pick))
        return _hit(surface, pick, hits, "matched", RULE_PAIR_MERGE, merged)

    pick = _pick_representative(remaining, by_id)
    return _hit(
        surface,
        pick,
        hits,
        "tie_break_most_chunks",
        RULE_MOST_CHUNKS,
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
    mentions_by_chunk: Mapping[str, set[str]] | None = None,
) -> list[ActorMatch]:
    """Store entity_id on each fact actor when the match is unique.

    Takes fact dicts, graph entity rows, and the section country.
    Optional mentions_by_chunk maps a chunk_id to entity ids from
    gold_kg_entity_mentions. Reads fact source.chunk_id for the chunk rule.
    Keeps the fact surface name. Sets official_name from canonical_name
    on a hit. Returns one ActorMatch per actor.
    """
    by_id = _entity_by_id(entities)
    matches: list[ActorMatch] = []
    for fact in facts:
        src = fact.get("source") or {}
        chunk_id = ""
        if isinstance(src, Mapping):
            chunk_id = str(src.get("chunk_id") or "")
        actors = fact.get("actors") or []
        updated: list[dict[str, Any]] = []
        for actor in actors:
            if not isinstance(actor, dict):
                continue
            row = dict(actor)
            result = match_name(
                str(row.get("name") or ""),
                entities,
                country,
                mentions_by_chunk=mentions_by_chunk,
                chunk_id=chunk_id,
            )
            matches.append(result)
            row.pop("match_candidate_ids", None)
            row.pop("match_rule", None)
            row.pop("merged_entity_ids", None)
            if result.entity_id:
                ent = by_id.get(result.entity_id, {})
                row["entity_id"] = result.entity_id
                row["official_name"] = display_name(
                    str(ent.get("canonical_name") or "")
                )
                graph_type = str(ent.get("entity_type") or "").strip()
                if graph_type:
                    row["actor_type"] = graph_type
                if result.rule:
                    row["match_rule"] = result.rule
                if result.merged_ids:
                    row["merged_entity_ids"] = list(result.merged_ids)
            else:
                row.pop("entity_id", None)
                row.pop("official_name", None)
                if result.candidate_ids:
                    row["match_candidate_ids"] = list(result.candidate_ids)
            updated.append(row)
        fact["actors"] = updated
    return matches


def match_rule_counts(matches: Sequence[ActorMatch]) -> dict[str, int]:
    """Return how many matches used each resolution rule.

    Takes ActorMatch rows from attach_matches. Skips empty and unmatched
    rows. Keys are unique, type, chunk_mention, pair_merge, most_chunks.
    """
    counts: Counter[str] = Counter()
    for item in matches:
        if not item.entity_id or not item.rule:
            continue
        counts[item.rule] += 1
    return {
        RULE_UNIQUE: counts.get(RULE_UNIQUE, 0),
        RULE_TYPE: counts.get(RULE_TYPE, 0),
        RULE_CHUNK_MENTION: counts.get(RULE_CHUNK_MENTION, 0),
        RULE_PAIR_MERGE: counts.get(RULE_PAIR_MERGE, 0),
        RULE_MOST_CHUNKS: counts.get(RULE_MOST_CHUNKS, 0),
    }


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
