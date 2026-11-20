"""Graph expansion helpers for retrieval.

These functions walk gold knowledge-graph rows from seed chunk IDs.
They return edges and fact lines that notebook 08 can attach to retrieval.
No Spark imports. Unit tests run locally.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence


@dataclass(frozen=True)
class GraphEdge:
    """One relationship reached from a seed chunk during a graph walk."""

    relationship_id: str
    subject_entity_id: str
    object_entity_id: str
    predicate: str
    source_chunk_id: str
    document_id: str
    hop: int
    seed_chunk_id: str


def index_entities_by_chunk(
    entities: Sequence[Mapping[str, Any]],
) -> dict[str, set[str]]:
    """Map each chunk ID to the entity IDs that list it in source_chunk_ids.

    *entities* are gold_kg_entities-shaped rows. Each must have entity_id
    and source_chunk_ids. Returns {chunk_id: {entity_id, ...}}.
    """
    out: dict[str, set[str]] = defaultdict(set)
    for ent in entities:
        eid = str(ent.get("entity_id") or "").strip()
        if not eid:
            continue
        for cid in ent.get("source_chunk_ids") or []:
            cid_s = str(cid or "").strip()
            if cid_s:
                out[cid_s].add(eid)
    return dict(out)


def _entity_degrees(
    relationships: Sequence[Mapping[str, Any]],
) -> dict[str, int]:
    deg: dict[str, int] = defaultdict(int)
    for rel in relationships:
        subj = str(rel.get("subject_entity_id") or "").strip()
        obj = str(rel.get("object_entity_id") or "").strip()
        if subj:
            deg[subj] += 1
        if obj:
            deg[obj] += 1
    return dict(deg)


def _adjacency(
    relationships: Sequence[Mapping[str, Any]],
) -> dict[str, list[tuple[Mapping[str, Any], str]]]:
    """entity_id -> list of (relationship_row, other_entity_id)."""
    adj: dict[str, list[tuple[Mapping[str, Any], str]]] = defaultdict(list)
    for rel in relationships:
        rid = str(rel.get("relationship_id") or "").strip()
        subj = str(rel.get("subject_entity_id") or "").strip()
        obj = str(rel.get("object_entity_id") or "").strip()
        if not rid or not subj or not obj:
            continue
        adj[subj].append((rel, obj))
        adj[obj].append((rel, subj))
    for eid in adj:
        adj[eid].sort(
            key=lambda pair: (
                str(pair[0].get("relationship_id") or ""),
                pair[1],
            )
        )
    return dict(adj)


@dataclass(frozen=True)
class GraphIndex:
    """Lookups built once from entities and relationships.

    ``by_chunk`` maps a chunk id to entity ids. ``degrees`` counts edges for
    each entity. ``adjacency`` lists the edges that touch each entity. Build
    it once with :func:`build_graph_index` and reuse it for every
    sub-section, so the rows are not scanned again for each walk.
    """

    by_chunk: Mapping[str, set]
    degrees: Mapping[str, int]
    adjacency: Mapping[str, list]
    has_relationships: bool


def build_graph_index(
    entities: Sequence[Mapping[str, Any]],
    relationships: Sequence[Mapping[str, Any]],
) -> GraphIndex:
    """Build a :class:`GraphIndex` from gold_kg_* shaped rows."""
    return GraphIndex(
        by_chunk=index_entities_by_chunk(entities),
        degrees=_entity_degrees(relationships),
        adjacency=_adjacency(relationships),
        has_relationships=bool(relationships),
    )


def walk_graph_indexed(
    seed_chunk_ids: Iterable[str],
    index: GraphIndex,
    *,
    max_hops: int = 1,
    hub_degree_cap: int = 25,
    max_edges: int = 60,
) -> list[GraphEdge]:
    """Walk relationships outward from entities on the seed chunks.

    Same walk as :func:`walk_graph`, but it reads a prebuilt
    :class:`GraphIndex`. Starts from entities whose source_chunk_ids
    intersect *seed_chunk_ids*. Collects edges up to *max_hops*. Keeps edges
    that touch a hub entity (degree above *hub_degree_cap*) but does not
    expand further through that hub. Stops after *max_edges* unique
    relationships.

    Returns edges ordered by hop, then relationship_id, then seed_chunk_id.
    """
    if max_hops < 1 or max_edges < 1:
        return []

    seeds = [str(c).strip() for c in seed_chunk_ids if str(c or "").strip()]
    if not seeds or not index.has_relationships:
        return []

    by_chunk = index.by_chunk
    degrees = index.degrees
    adj = index.adjacency

    # First seed chunk (stable order) that introduces each entity.
    seed_origin: dict[str, str] = {}
    for cid in sorted(seeds):
        for eid in sorted(by_chunk.get(cid, ())):
            if eid not in seed_origin:
                seed_origin[eid] = cid

    if not seed_origin:
        return []

    # (entity_id, hop_of_arrival, seed_chunk_id). Hop 0 = seed entity.
    frontier: deque[tuple[str, int, str]] = deque()
    for eid in sorted(seed_origin):
        frontier.append((eid, 0, seed_origin[eid]))

    expanded: set[str] = set()
    seen_rels: set[str] = set()
    collected: list[GraphEdge] = []

    while frontier and len(collected) < max_edges:
        entity_id, hop, seed_cid = frontier.popleft()
        if entity_id in expanded:
            continue
        expanded.add(entity_id)

        next_hop = hop + 1
        if next_hop > max_hops:
            continue

        is_hub = degrees.get(entity_id, 0) > hub_degree_cap

        for rel, other in adj.get(entity_id, ()):
            if len(collected) >= max_edges:
                break
            rid = str(rel.get("relationship_id") or "")
            if not rid or rid in seen_rels:
                continue
            seen_rels.add(rid)
            collected.append(
                GraphEdge(
                    relationship_id=rid,
                    subject_entity_id=str(rel.get("subject_entity_id") or ""),
                    object_entity_id=str(rel.get("object_entity_id") or ""),
                    predicate=str(rel.get("predicate") or ""),
                    source_chunk_id=str(rel.get("source_chunk_id") or ""),
                    document_id=str(rel.get("document_id") or ""),
                    hop=next_hop,
                    seed_chunk_id=seed_cid,
                )
            )
            if is_hub:
                continue
            if degrees.get(other, 0) > hub_degree_cap:
                continue
            if next_hop < max_hops and other not in expanded:
                frontier.append((other, next_hop, seed_cid))

    collected.sort(
        key=lambda e: (e.hop, e.relationship_id, e.seed_chunk_id)
    )
    return collected


def walk_graph(
    seed_chunk_ids: Iterable[str],
    entities: Sequence[Mapping[str, Any]],
    relationships: Sequence[Mapping[str, Any]],
    *,
    max_hops: int = 2,
    hub_degree_cap: int = 25,
    max_edges: int = 60,
) -> list[GraphEdge]:
    """Walk relationships outward from entities on the seed chunks.

    Builds a :class:`GraphIndex` for this one call, then calls
    :func:`walk_graph_indexed`. Use ``build_graph_index`` once and
    ``walk_graph_indexed`` when you walk many sub-sections.
    """
    if not relationships:
        return []
    return walk_graph_indexed(
        seed_chunk_ids,
        build_graph_index(entities, relationships),
        max_hops=max_hops,
        hub_degree_cap=hub_degree_cap,
        max_edges=max_edges,
    )


def candidate_chunk_ids(
    edges: Sequence[GraphEdge],
    present_ids: Iterable[str],
) -> list[str]:
    """Return new source_chunk_ids from *edges* that are not already present.

    Preserves first-seen walk order. Skips empty chunk IDs.
    """
    present = {str(c).strip() for c in present_ids if str(c or "").strip()}
    out: list[str] = []
    seen: set[str] = set()
    for edge in edges:
        cid = (edge.source_chunk_id or "").strip()
        if not cid or cid in present or cid in seen:
            continue
        seen.add(cid)
        out.append(cid)
    return out


def graph_fact_lines(
    edges: Sequence[GraphEdge],
    entity_by_id: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Turn walked edges into short fact dicts for the extraction payload.

    Each dict has graph_fact_id (g_ + relationship_id), subject, predicate,
    object, source_chunk_id, document_id, and hop. Subject and object use
    canonical_name when known, otherwise the entity id.
    """

    def _name(eid: str) -> str:
        row = entity_by_id.get(eid) or {}
        name = str(row.get("canonical_name") or "").strip()
        return name or eid

    lines: list[dict[str, Any]] = []
    for edge in edges:
        lines.append(
            {
                "graph_fact_id": f"g_{edge.relationship_id}",
                "subject": _name(edge.subject_entity_id),
                "predicate": edge.predicate,
                "object": _name(edge.object_entity_id),
                "source_chunk_id": edge.source_chunk_id,
                "document_id": edge.document_id,
                "hop": edge.hop,
            }
        )
    return lines
