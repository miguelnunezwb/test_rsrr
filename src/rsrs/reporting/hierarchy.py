"""Roll fact entities up with confirmed part_of edges.

part_of is the only containment edge. The child is subject_entity_id.
The parent is object_entity_id. A missing edge means the parent is
unknown. A cycle raises HierarchyCycleError.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

PART_OF = "part_of"


class HierarchyCycleError(ValueError):
    """Raised when part_of edges form a cycle."""


@dataclass(frozen=True)
class ResolvedEntity:
    """One entity after a part_of walk to its root."""

    entity_id: str
    official_name: str
    entity_type: str
    aliases: tuple[str, ...]
    parent_entity_id: str | None
    parent_body: str
    parent_unknown: bool
    root_entity_id: str
    depth: int


def _entity_by_id(
    entities: Sequence[Mapping[str, Any]],
) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for ent in entities:
        eid = str(ent.get("entity_id") or "").strip()
        if eid and eid not in out:
            out[eid] = ent
    return out


def _aliases(entity: Mapping[str, Any]) -> tuple[str, ...]:
    raw = entity.get("aliases") or []
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        return ()
    return tuple(str(x).strip() for x in raw if str(x).strip())


def parent_by_child(
    relationships: Sequence[Mapping[str, Any]],
) -> dict[str, str]:
    """Map each child entity_id to its part_of parent.

    Takes gold_kg_relationships-shaped rows. Ignores every predicate
    except part_of. One child keeps one parent. The first id in sorted
    relationship_id order wins.
    """
    pairs: list[tuple[str, str, str]] = []
    for rel in relationships:
        pred = str(rel.get("predicate") or "").strip()
        if pred != PART_OF:
            continue
        child = str(rel.get("subject_entity_id") or "").strip()
        parent = str(rel.get("object_entity_id") or "").strip()
        if not child or not parent or child == parent:
            continue
        rid = str(rel.get("relationship_id") or "")
        pairs.append((rid, child, parent))
    pairs.sort()
    out: dict[str, str] = {}
    for _rid, child, parent in pairs:
        if child not in out:
            out[child] = parent
    return out


def walk_to_root(
    entity_id: str,
    parents: Mapping[str, str],
) -> tuple[str, int]:
    """Walk part_of parents until the root.

    Takes one entity_id and a child-to-parent map.
    Returns (root_entity_id, depth). The root has depth 0.
    Raises HierarchyCycleError when the walk repeats a node.
    """
    eid = str(entity_id or "").strip()
    if not eid:
        raise ValueError("entity_id is required")
    seen: list[str] = []
    cur = eid
    while True:
        if cur in seen:
            loop = " -> ".join(seen + [cur])
            raise HierarchyCycleError(f"part_of cycle: {loop}")
        seen.append(cur)
        parent = parents.get(cur)
        if not parent:
            return cur, len(seen) - 1
        cur = parent


def resolve_hierarchy(
    entity_ids: Sequence[str],
    entities: Sequence[Mapping[str, Any]],
    relationships: Sequence[Mapping[str, Any]],
) -> dict[str, ResolvedEntity]:
    """Resolve parent, root, and depth for each entity id.

    Takes entity ids, gold_kg_entities rows, and relationship rows.
    Uses only part_of. A missing parent sets parent_unknown.
    """
    by_id = _entity_by_id(entities)
    parents = parent_by_child(relationships)
    out: dict[str, ResolvedEntity] = {}
    for raw_id in entity_ids:
        eid = str(raw_id or "").strip()
        if not eid or eid in out:
            continue
        parent_id = parents.get(eid)
        root_id, depth = walk_to_root(eid, parents)
        ent = by_id.get(eid, {})
        parent_ent = by_id.get(parent_id or "", {})
        official = str(ent.get("canonical_name") or "")
        parent_body = str(parent_ent.get("canonical_name") or "") if parent_id else ""
        out[eid] = ResolvedEntity(
            entity_id=eid,
            official_name=official,
            entity_type=str(ent.get("entity_type") or "").strip(),
            aliases=_aliases(ent),
            parent_entity_id=parent_id,
            parent_body=parent_body,
            parent_unknown=parent_id is None,
            root_entity_id=root_id,
            depth=depth,
        )
    return out


def _fact_entity_ids(facts: Sequence[Mapping[str, Any]]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for fact in facts:
        for actor in fact.get("actors") or []:
            if not isinstance(actor, Mapping):
                continue
            eid = str(actor.get("entity_id") or "").strip()
            if not eid or eid in seen:
                continue
            seen.add(eid)
            out.append(eid)
    return out


def _display_root(
    entity_id: str,
    parents: Mapping[str, str],
    allowed: set[str],
) -> str:
    """Walk up part_of while the parent is also in this section's facts."""
    cur = entity_id
    seen: set[str] = set()
    while True:
        if cur in seen:
            raise HierarchyCycleError(f"part_of cycle while finding table root: {cur}")
        seen.add(cur)
        parent = parents.get(cur)
        if not parent or parent not in allowed:
            return cur
        cur = parent


def _level_by_entity(facts: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    out: dict[str, str] = {}
    for fact in facts:
        for actor in fact.get("actors") or []:
            if not isinstance(actor, Mapping):
                continue
            eid = str(actor.get("entity_id") or "").strip()
            if not eid or eid in out:
                continue
            level = str(actor.get("level") or "").strip()
            out[eid] = level or "Unclear"
    return out


def build_table_actors(
    facts: Sequence[Mapping[str, Any]],
    entities: Sequence[Mapping[str, Any]],
    relationships: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Build the table_actors allowlist for one section's facts.

    Takes facts that already store entity_id, plus graph rows.
    Only matched fact entities become rows or rolled_up_from children.
    A child joins the parent row only when that parent is also in the
    facts. An unmatched name is omitted.
    """
    fact_ids = _fact_entity_ids(facts)
    if not fact_ids:
        return []
    allowed = set(fact_ids)
    resolved = resolve_hierarchy(fact_ids, entities, relationships)
    parents = parent_by_child(relationships)
    levels = _level_by_entity(facts)

    root_order: list[str] = []
    children: dict[str, list[str]] = {}
    seen_roots: set[str] = set()
    for eid in fact_ids:
        root = _display_root(eid, parents, allowed)
        if root not in seen_roots:
            seen_roots.add(root)
            root_order.append(root)
        if eid != root:
            bucket = children.setdefault(root, [])
            if eid not in bucket:
                bucket.append(eid)

    rows: list[dict[str, Any]] = []
    for root in root_order:
        node = resolved.get(root)
        official = node.official_name if node else root
        rolled: list[dict[str, Any]] = []
        for child_id in children.get(root, []):
            child = resolved.get(child_id)
            rolled.append(
                {
                    "actor_id": child_id,
                    "official_name": child.official_name if child else child_id,
                    "acronym": None,
                }
            )
        rows.append(
            {
                "actor_id": root,
                "official_name": official or root,
                "acronym": None,
                "level": levels.get(root, "Unclear"),
                "parent_unknown": bool(node.parent_unknown) if node else True,
                "rolled_up_from": rolled,
            }
        )
    return rows


def build_actor_records(
    entity_ids: Sequence[str],
    entities: Sequence[Mapping[str, Any]],
    relationships: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Build actor registry rows from matched entity ids.

    Takes entity ids, graph entity rows, and relationship rows.
    Sets actor_id from entity_id and official_name from canonical_name.
    Sets parent_body from the same part_of parent used for roll-up.
    """
    resolved = resolve_hierarchy(entity_ids, entities, relationships)
    records: list[dict[str, Any]] = []
    for eid in entity_ids:
        node = resolved.get(eid)
        if node is None:
            continue
        aliases = list(node.aliases)
        surface = [node.official_name, *aliases]
        records.append(
            {
                "actor_id": node.entity_id,
                "official_name": node.official_name,
                "canonical_name": node.official_name,
                "aliases": aliases,
                "acronym": None,
                "actor_type": node.entity_type,
                "parent_actor_id": node.parent_entity_id,
                "parent_body": node.parent_body,
                "parent_unknown": node.parent_unknown,
                "root_entity_id": node.root_entity_id,
                "top_level_actor_id": node.root_entity_id,
                "depth": node.depth,
                "surface_forms": [s for s in surface if s],
                "level": "Unclear",
                "gloss_status": "name_only",
                "role_gloss": None,
            }
        )
    return records


def identity_gaps(unmatched: Sequence[Mapping[str, Any] | Any]) -> list[dict[str, Any]]:
    """Turn unmatched fact names into actor registry identity_gaps.

    Takes ActorMatch rows or mappings with surface_name and candidate_ids.
    Does not invent an actor_id.
    """
    gaps: list[dict[str, Any]] = []
    for item in unmatched:
        if isinstance(item, Mapping):
            surface = str(item.get("surface_name") or item.get("name") or "").strip()
            candidates = tuple(
                str(x).strip()
                for x in (item.get("candidate_ids") or item.get("match_candidate_ids") or [])
                if str(x).strip()
            )
            reason = str(item.get("reason") or "")
        else:
            surface = str(getattr(item, "surface_name", "") or "").strip()
            candidates = tuple(getattr(item, "candidate_ids", ()) or ())
            reason = str(getattr(item, "reason", "") or "")
        if not surface and not candidates:
            continue
        if not reason:
            reason = "ambiguous" if candidates else "unmatched"
        gaps.append(
            {
                "actor_id": "",
                "official_name": surface,
                "surface_name": surface,
                "reason": reason,
                "candidate_entity_ids": list(candidates),
                "missing_gloss": True,
                "missing_parent": True,
            }
        )
    return gaps
