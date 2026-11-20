"""Limit actor registry rows to what one writing step supports.

The actor registry is matched against the whole country graph. That keeps
names and ids the same across steps. This module then trims each actor to
the step. Notebook 09 calls it after build_actor_records.

An actor stays when the step's facts name it, when the step's chunks hold
one of its source chunk ids, or when the step text holds its official name.
An alias stays when a step fact uses it, or when it appears in the step text.
The parent fields stay as they are. A step does not have to name a parent.
"""

from __future__ import annotations

import ast
import re
from typing import Any, Iterable, Mapping, Sequence

from rsrs.reporting.entities import normalize_name

STEP_EVIDENCE_GRAPH = "graph"
STEP_EVIDENCE_FACTS = "facts_only"
STEP_EVIDENCE_TEXT = "text_only"
STEP_EVIDENCE_UNCHECKED = "unchecked"


def entity_chunk_ids(entity: Mapping[str, Any]) -> list[str]:
    """Return the source chunk ids of one graph entity as a list.

    Takes a gold_kg_entities row. The value can be a list or text such as
    '[a, b]'. Returns an empty list when the row has no chunk ids.
    """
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


def actor_source_chunk_ids(
    actors: Sequence[Mapping[str, Any]],
    entities: Sequence[Mapping[str, Any]],
) -> list[str]:
    """Return the sorted source chunk ids of the entities behind these actors.

    Notebook 09 sends these ids to the step lookup query, so the query stays
    small.
    """
    by_id = _entity_by_id(entities)
    out: set[str] = set()
    for actor in actors:
        ent = by_id.get(str(actor.get("actor_id") or "").strip())
        if ent:
            out.update(entity_chunk_ids(ent))
    return sorted(out)


def fact_names_by_entity(
    facts: Iterable[Mapping[str, Any]],
) -> dict[str, set[str]]:
    """Map each entity_id to the normalized surface names the facts use.

    Takes facts after attach_matches. Skips actors with no entity_id.
    """
    out: dict[str, set[str]] = {}
    for fact in facts:
        for actor in fact.get("actors") or []:
            if not isinstance(actor, Mapping):
                continue
            eid = str(actor.get("entity_id") or "").strip()
            if not eid:
                continue
            key = normalize_name(str(actor.get("name") or ""))
            if key:
                out.setdefault(eid, set()).add(key)
    return out


def _entity_by_id(
    entities: Sequence[Mapping[str, Any]],
) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for ent in entities:
        eid = str(ent.get("entity_id") or "").strip()
        if eid and eid not in out:
            out[eid] = ent
    return out


def normalize_evidence_text(texts: Iterable[str]) -> str:
    """Join chunk texts into one normalized string for name lookups."""
    return normalize_name("\n".join(t for t in texts if t))


def _in_text(name_key: str, evidence: str) -> bool:
    """Return True when a normalized name appears as whole words."""
    if not name_key or not evidence:
        return False
    pattern = r"(?<!\w)" + re.escape(name_key) + r"(?!\w)"
    return re.search(pattern, evidence) is not None


def scope_actors_to_step(
    actors: Sequence[Mapping[str, Any]],
    entities: Sequence[Mapping[str, Any]],
    *,
    fact_names: Mapping[str, set[str]],
    evidence_text: str,
    step_chunk_ids: set[str] | None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Trim actor registry rows to one writing step.

    Takes rows from build_actor_records, the country graph entities, the
    surface names that the step's facts use for each entity, the normalized
    step chunk text, and the set of step chunk ids. Pass None for
    step_chunk_ids when the lookup was not possible. Then the graph check
    is skipped and step_evidence reads "unchecked" for actors with no other
    proof.

    Returns (kept_actors, stats). Each kept row gets step_evidence and drops
    aliases that the step does not support. parent_actor_id, parent_body,
    root ids, and depth are left alone.
    """
    by_id = _entity_by_id(entities)
    kept: list[dict[str, Any]] = []
    dropped_actor_ids: list[str] = []
    aliases_dropped = 0

    for actor in actors:
        aid = str(actor.get("actor_id") or "").strip()
        ent = by_id.get(aid, {})
        names = fact_names.get(aid, set())

        in_graph = False
        if step_chunk_ids is not None:
            in_graph = bool(set(entity_chunk_ids(ent)) & step_chunk_ids)

        official_key = normalize_name(str(actor.get("official_name") or ""))
        in_text = _in_text(official_key, evidence_text)

        if in_graph:
            evidence = STEP_EVIDENCE_GRAPH
        elif names:
            evidence = STEP_EVIDENCE_FACTS
        elif in_text:
            evidence = STEP_EVIDENCE_TEXT
        elif step_chunk_ids is None:
            evidence = STEP_EVIDENCE_UNCHECKED
        else:
            dropped_actor_ids.append(aid)
            continue

        row = dict(actor)
        kept_aliases: list[str] = []
        seen: set[str] = set()
        for alias in actor.get("aliases") or []:
            key = normalize_name(str(alias))
            if not key or key in seen:
                continue
            seen.add(key)
            if key in names or _in_text(key, evidence_text):
                kept_aliases.append(alias)
            else:
                aliases_dropped += 1

        official = str(row.get("official_name") or "")
        row["aliases"] = kept_aliases
        row["surface_forms"] = [s for s in [official, *kept_aliases] if s]
        row["step_evidence"] = evidence
        kept.append(row)

    stats = {
        "actors_in": len(actors),
        "actors_kept": len(kept),
        "actors_dropped": len(dropped_actor_ids),
        "dropped_actor_ids": dropped_actor_ids,
        "aliases_dropped": aliases_dropped,
        "graph_checked": step_chunk_ids is not None,
    }
    return kept, stats
