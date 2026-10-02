"""Parent passage helpers for retrieval.

These functions attach known entity ids to chunks and find parent
passages. They reuse the part_of walk from rsrs.reporting.hierarchy.
They do not invent part_of rows. No Spark imports. Unit tests run locally.

Databricks AI Search on this STANDARD endpoint cannot index MAP or
ARRAY<STRUCT>. Store entity_ids and ancestor_entity_ids as
pipe-delimited STRING values. Example: "e1|e2". Empty means no ids.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from rsrs.reporting.hierarchy import parent_by_child, walk_to_root

ID_SEPARATOR = "|"
_MIN_PARENT_NAME_LEN = 4


def encode_entity_ids(ids: Sequence[str]) -> str:
    """Join entity ids into a pipe-delimited string.

    Takes a list of entity ids. Returns one STRING value for a
    retrieval table column. Empty means no ids. Drops blanks and
    duplicates. Sorts the ids so the string is stable.

    Databricks AI Search on this STANDARD endpoint cannot index MAP
    or ARRAY<STRUCT>. A pipe-delimited STRING is the storage type.
    """
    seen: set[str] = set()
    cleaned: list[str] = []
    for raw in ids:
        eid = str(raw or "").strip()
        if not eid or eid in seen:
            continue
        seen.add(eid)
        cleaned.append(eid)
    cleaned.sort()
    return ID_SEPARATOR.join(cleaned)


def decode_entity_ids(encoded: str | None) -> list[str]:
    """Split a pipe-delimited entity id string.

    Takes the STRING stored on gold_retrieval_chunks_hier. Returns
    the entity ids. Empty or blank input returns an empty list.
    """
    if encoded is None:
        return []
    text = str(encoded).strip()
    if not text:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for part in text.split(ID_SEPARATOR):
        eid = part.strip()
        if not eid or eid in seen:
            continue
        seen.add(eid)
        out.append(eid)
    return out


def _source_chunk_ids(entity: Mapping[str, Any]) -> list[str]:
    raw = entity.get("source_chunk_ids") or []
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        cid = str(item or "").strip()
        if not cid or cid in seen:
            continue
        seen.add(cid)
        out.append(cid)
    return out


def entity_ids_for_chunk(
    chunk_id: str,
    entities: Sequence[Mapping[str, Any]],
) -> list[str]:
    """Return entity ids whose source_chunk_ids include this chunk.

    Takes one chunk_id and gold_kg_entities-shaped rows. Each entity
    lists the chunks where it was seen. Returns sorted unique ids.
    """
    cid = str(chunk_id or "").strip()
    if not cid:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for ent in entities:
        eid = str(ent.get("entity_id") or "").strip()
        if not eid or eid in seen:
            continue
        if cid in _source_chunk_ids(ent):
            seen.add(eid)
            found.append(eid)
    found.sort()
    return found


def ancestor_entity_ids_for_entities(
    entity_ids: Sequence[str],
    relationships: Sequence[Mapping[str, Any]],
) -> list[str]:
    """Return ancestor ids from confirmed part_of paths only.

    Takes entity ids and gold_kg_relationships-shaped rows. Uses
    parent_by_child and walk_to_root from rsrs.reporting.hierarchy.
    Only part_of counts. reports_to does not add an ancestor.
    Empty means no path. Empty does not mean the actor is top-level.
    """
    parents = parent_by_child(relationships)
    collected: list[str] = []
    seen: set[str] = set()
    for raw in entity_ids:
        eid = str(raw or "").strip()
        if not eid:
            continue
        walk_to_root(eid, parents)
        cur = eid
        while True:
            parent = parents.get(cur)
            if not parent:
                break
            if parent not in seen:
                seen.add(parent)
                collected.append(parent)
            cur = parent
    collected.sort()
    return collected


def _entity_by_id(
    entities: Sequence[Mapping[str, Any]],
) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for ent in entities:
        eid = str(ent.get("entity_id") or "").strip()
        if eid and eid not in out:
            out[eid] = ent
    return out


def confirmed_parent_chunk_ids(
    seed_chunk: str,
    entities: Sequence[Mapping[str, Any]],
    relationships: Sequence[Mapping[str, Any]],
) -> list[str]:
    """Return parent entity source_chunk_ids for a confirmed part_of edge.

    Takes a seed chunk_id, gold_kg_entities rows, and relationship
    rows. Finds entities on the seed chunk. When a part_of parent
    exists, returns that parent's source_chunk_ids. Skips the seed
    chunk itself. Empty when no confirmed parent exists.
    """
    seed = str(seed_chunk or "").strip()
    if not seed:
        return []
    child_ids = entity_ids_for_chunk(seed, entities)
    if not child_ids:
        return []
    parents = parent_by_child(relationships)
    by_id = _entity_by_id(entities)
    out: list[str] = []
    seen: set[str] = set()
    for child in child_ids:
        parent = parents.get(child)
        if not parent:
            continue
        parent_ent = by_id.get(parent)
        if parent_ent is None:
            continue
        for cid in _source_chunk_ids(parent_ent):
            if not cid or cid == seed or cid in seen:
                continue
            seen.add(cid)
            out.append(cid)
    out.sort()
    return out


def _canonical_name(entity: Mapping[str, Any]) -> str:
    return str(entity.get("canonical_name") or "").strip()


def _heading(row: Mapping[str, Any]) -> str:
    return str(row.get("section_heading") or "").strip()


def likely_parent_chunk_ids(
    seed_chunk_row: Mapping[str, Any],
    same_document_rows: Sequence[Mapping[str, Any]],
    entities: Sequence[Mapping[str, Any]],
) -> list[str]:
    """Return extra same-document chunk ids that look like a parent passage.

    Use this when the seed has no confirmed part_of parent. Uses the
    seed section_heading. Also uses a parent name that appears inside
    a child name. Returns extra chunk ids from the same document.
    Never invents a part_of row. Those hits are extra context only.
    They are not confirmed containment.
    """
    seed = str(seed_chunk_row.get("chunk_id") or "").strip()
    if not seed:
        return []

    doc_ids: set[str] = set()
    row_by_id: dict[str, Mapping[str, Any]] = {}
    for row in same_document_rows:
        cid = str(row.get("chunk_id") or "").strip()
        if not cid:
            continue
        doc_ids.add(cid)
        if cid not in row_by_id:
            row_by_id[cid] = row

    found: list[str] = []
    seen: set[str] = set()

    def _add(cid: str) -> None:
        if cid and cid != seed and cid in doc_ids and cid not in seen:
            seen.add(cid)
            found.append(cid)

    seed_heading = _heading(seed_chunk_row)
    seed_h = seed_heading.casefold()
    if seed_h:
        for cid, row in row_by_id.items():
            other = _heading(row)
            other_h = other.casefold()
            if not other_h or other_h == seed_h:
                continue
            if len(other_h) >= len(seed_h):
                continue
            if seed_h.startswith(other_h) or other_h in seed_h:
                _add(cid)

    seed_entities = [
        ent
        for ent in entities
        if seed in _source_chunk_ids(ent) and str(ent.get("entity_id") or "").strip()
    ]
    for child in seed_entities:
        child_name = _canonical_name(child).casefold()
        if not child_name:
            continue
        for other in entities:
            other_id = str(other.get("entity_id") or "").strip()
            child_id = str(child.get("entity_id") or "").strip()
            if not other_id or other_id == child_id:
                continue
            parent_name = _canonical_name(other)
            if len(parent_name) < _MIN_PARENT_NAME_LEN:
                continue
            parent_h = parent_name.casefold()
            if parent_h == child_name:
                continue
            if parent_h not in child_name:
                continue
            for cid in _source_chunk_ids(other):
                _add(cid)

    found.sort()
    return found
