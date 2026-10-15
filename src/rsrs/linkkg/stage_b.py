"""Stage B entity mapping and identity memory.

Maps mentions to canonical entities and updates per-document identity memory.
Also normalizes controlled concept surfaces to ontology entity ids.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, replace
from typing import Any, Mapping, Sequence

from rsrs.linkkg.ontology import Ontology, category_mode
from rsrs.linkkg.provenance import concept_entity_id, deterministic_id
from rsrs.linkkg.records import CanonicalEntity, IdentityMemory, MentionMapping

_ROLE_SUBCATEGORY = "individual role"
_INSTITUTION_SUBCATEGORY = "institution or public body"

# Detect synthetic list-like canonical names (methodology rule 6).
# Punctuation joiners work across languages. Word conjunctions come from
# an optional profile or locale list passed to the conjunction check.
_CONCAT_PUNCT_RE = re.compile(r"\s*(?:/|;|&)\s+|,\s+(?=\S)")
_DEFAULT_NAME_CONJUNCTIONS = frozenset({"and", "et", "y", "e", "und", "och"})


def _is_role_subcategory(sub_category: str) -> bool:
    return (sub_category or "").strip().casefold() == _ROLE_SUBCATEGORY


def _is_institution_subcategory(sub_category: str) -> bool:
    return (sub_category or "").strip().casefold() == _INSTITUTION_SUBCATEGORY


def _role_institution_conflict(a: CanonicalEntity, b: CanonicalEntity) -> bool:
    """Return True when one entity is a role and the other is an institution."""
    return (
        _is_role_subcategory(a.entity_sub_category)
        and _is_institution_subcategory(b.entity_sub_category)
    ) or (
        _is_institution_subcategory(a.entity_sub_category)
        and _is_role_subcategory(b.entity_sub_category)
    )


def _looks_like_concatenated_plural(
    name: str,
    *,
    conjunctions: frozenset[str] | None = None,
) -> bool:
    """Return True when a name looks like a joined list of members.

    Takes a name string and an optional conjunction set. Returns a boolean.

    Punctuation joiners work across languages. Word conjunctions default to a
    small multi-language set. Pass *conjunctions* from project or locale
    config to override the default set.
    """
    text = (name or "").strip()
    if not text:
        return False
    words = conjunctions if conjunctions is not None else _DEFAULT_NAME_CONJUNCTIONS
    if _CONCAT_PUNCT_RE.search(text):
        parts = re.split(r"\s*(?:/|;|&|,)\s*", text)
        segments = [p.strip() for p in parts if p.strip()]
        return len(segments) >= 2 and all(len(s) >= 2 for s in segments[:2])
    # Word conjunctions must appear as separate tokens with spaces.
    for conj in words:
        pattern = re.compile(
            rf"\s+{re.escape(conj)}\s+",
            re.IGNORECASE,
        )
        if pattern.search(text):
            parts = pattern.split(text)
            segments = [p.strip() for p in parts if p.strip()]
            if len(segments) >= 2 and all(len(s) >= 2 for s in segments[:2]):
                return True
    return False


def mapping_canonical_id(mapping: MentionMapping) -> str | None:
    """Return the mapped entity id from a Stage B mapping.

    Takes a :class:`MentionMapping`. Returns the canonical entity id when
    ``status`` is ``"mapped"``. Returns ``None`` when unresolved or rejected.
    """
    if mapping.status != "mapped":
        return None
    return mapping.canonical_entity_id


def _unique_join(*sequences: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    """Merge string sequences and drop empty or duplicate values."""
    seen: dict[str, None] = {}
    for seq in sequences:
        for item in seq:
            if item and item not in seen:
                seen[item] = None
    return tuple(seen)


def _merge_entity(prior: CanonicalEntity, incoming: CanonicalEntity) -> CanonicalEntity:
    """Merge two canonical entities with the same entity id.

    Takes prior and incoming :class:`CanonicalEntity` records. Returns one
    merged entity. Never collapses a role entity into an institution entity.
    """
    if _role_institution_conflict(prior, incoming):
        # Keep the prior name. Only attach new mention and chunk ids.
        return CanonicalEntity(
            entity_id=prior.entity_id,
            canonical_name=prior.canonical_name,
            entity_category=prior.entity_category,
            entity_sub_category=prior.entity_sub_category,
            processing_mode=prior.processing_mode,
            node_origin=prior.node_origin,
            aliases=_unique_join(
                prior.aliases,
                incoming.aliases,
                (incoming.canonical_name,) if incoming.canonical_name else (),
            ),
            description=prior.description or incoming.description,
            status=prior.status,
            source_mention_ids=_unique_join(
                prior.source_mention_ids, incoming.source_mention_ids
            ),
            source_chunk_ids=_unique_join(
                prior.source_chunk_ids, incoming.source_chunk_ids
            ),
            memory_version=prior.memory_version,
            provenance=prior.provenance,
            country=prior.country if prior.country is not None else incoming.country,
            administrative_level=(
                prior.administrative_level
                if prior.administrative_level is not None
                else incoming.administrative_level
            ),
        )

    # A fuller official name may replace the prior name (methodology rule 8).
    # Skip names that look like concatenated plural lists.
    if (
        incoming.canonical_name
        and incoming.canonical_name != prior.canonical_name
        and not _looks_like_concatenated_plural(incoming.canonical_name)
    ):
        canonical_name = incoming.canonical_name
        preserved_prior_name = prior.canonical_name
    else:
        canonical_name = prior.canonical_name or incoming.canonical_name
        preserved_prior_name = ""

    aliases = _unique_join(
        prior.aliases,
        incoming.aliases,
        (preserved_prior_name,) if preserved_prior_name else (),
    )

    return CanonicalEntity(
        entity_id=prior.entity_id,
        canonical_name=canonical_name,
        entity_category=incoming.entity_category or prior.entity_category,
        entity_sub_category=(
            incoming.entity_sub_category or prior.entity_sub_category
        ),
        processing_mode=incoming.processing_mode or prior.processing_mode,
        node_origin=incoming.node_origin or prior.node_origin,
        aliases=aliases,
        description=incoming.description or prior.description,
        status=incoming.status or prior.status,
        source_mention_ids=_unique_join(
            prior.source_mention_ids, incoming.source_mention_ids
        ),
        source_chunk_ids=_unique_join(
            prior.source_chunk_ids, incoming.source_chunk_ids
        ),
        memory_version=incoming.memory_version or prior.memory_version,
        provenance=incoming.provenance,
        country=incoming.country if incoming.country is not None else prior.country,
        administrative_level=(
            incoming.administrative_level
            if incoming.administrative_level is not None
            else prior.administrative_level
        ),
    )


def _associate_mappings(
    by_id: dict[str, CanonicalEntity],
    mappings: list[MentionMapping],
) -> None:
    """Attach mapped mention ids to canonical entities in a dict.

    Takes a dict of entities keyed by entity id and a mapping list. Updates
    the dict in place. Skips unresolved mappings and unknown entity ids.
    """
    for mapping in mappings:
        eid = mapping_canonical_id(mapping)
        if eid is None:
            continue
        ent = by_id.get(eid)
        if ent is None:
            continue
        if mapping.mention_id in ent.source_mention_ids:
            continue
        by_id[eid] = CanonicalEntity(
            entity_id=ent.entity_id,
            canonical_name=ent.canonical_name,
            entity_category=ent.entity_category,
            entity_sub_category=ent.entity_sub_category,
            processing_mode=ent.processing_mode,
            node_origin=ent.node_origin,
            aliases=ent.aliases,
            description=ent.description,
            status=ent.status,
            source_mention_ids=_unique_join(
                ent.source_mention_ids, (mapping.mention_id,)
            ),
            source_chunk_ids=ent.source_chunk_ids,
            memory_version=ent.memory_version,
            provenance=ent.provenance,
            country=ent.country,
            administrative_level=ent.administrative_level,
        )


def _entity_fingerprint(entity: CanonicalEntity) -> str:
    """Build a stable content fingerprint for one canonical entity."""
    return "|".join(
        (
            entity.entity_id,
            entity.canonical_name,
            entity.entity_sub_category,
            entity.status,
            ",".join(entity.aliases),
            ",".join(entity.source_mention_ids),
            ",".join(entity.source_chunk_ids),
        )
    )


def update_memory(
    memory: IdentityMemory,
    mappings: list[MentionMapping],
    entities: list[CanonicalEntity],
    *,
    after_chunk_id: str,
) -> IdentityMemory:
    """Return updated identity memory after processing one chunk.

    Takes current memory, Stage B mappings, new entities, and the chunk id
    just processed. Returns a new :class:`IdentityMemory`.

    Merges entities by ``entity_id`` in caller list order. Keeps role and
    institution entities separate. Skips synthetic concatenated plural names.
    Attaches mapped mention ids from *mappings*. Unresolved mappings never
    create entities. The memory version is idempotent for the same inputs.
    """
    by_id: dict[str, CanonicalEntity] = {e.entity_id: e for e in memory.entities}

    for ent in entities:
        if _looks_like_concatenated_plural(ent.canonical_name):
            # Skip synthetic plural list names.
            continue
        prior = by_id.get(ent.entity_id)
        if prior is None:
            by_id[ent.entity_id] = ent
            continue
        by_id[ent.entity_id] = _merge_entity(prior, ent)

    _associate_mappings(by_id, mappings)

    merged = tuple(sorted(by_id.values(), key=lambda e: e.entity_id))
    new_version = deterministic_id(
        "memory",
        memory.country,
        memory.document_id,
        memory.entity_category,
        memory.processing_mode,
        after_chunk_id,
        *(_entity_fingerprint(e) for e in merged),
        length=16,
    )

    # Write the new memory version onto every entity record.
    stamped = tuple(
        CanonicalEntity(
            entity_id=e.entity_id,
            canonical_name=e.canonical_name,
            entity_category=e.entity_category,
            entity_sub_category=e.entity_sub_category,
            processing_mode=e.processing_mode,
            node_origin=e.node_origin,
            aliases=e.aliases,
            description=e.description,
            status=e.status,
            source_mention_ids=e.source_mention_ids,
            source_chunk_ids=e.source_chunk_ids,
            memory_version=new_version,
            provenance=e.provenance,
            country=e.country,
            administrative_level=e.administrative_level,
        )
        for e in merged
    )

    if (
        memory.after_chunk_id == after_chunk_id
        and memory.version == new_version
        and memory.entities == stamped
    ):
        return memory

    return IdentityMemory(
        country=memory.country,
        document_id=memory.document_id,
        entity_category=memory.entity_category,
        processing_mode=memory.processing_mode,
        ontology_fingerprint=memory.ontology_fingerprint,
        prompt_fingerprint=memory.prompt_fingerprint,
        model=memory.model,
        reasoning_effort=memory.reasoning_effort,
        version=new_version,
        entities=stamped,
        after_chunk_id=after_chunk_id,
    )


def normalize_concept(
    surface: str,
    *,
    ontology: Ontology,
    category: str,
) -> str | None:
    """Map a surface string to a controlled concept entity id.

    Takes a surface string, ontology, and category. Returns an entity id or
    ``None`` when no match exists.

    Only controlled and hybrid categories are eligible. Matching is exact
    after strip and casefold against ontology labels and optional labels.
    Never invents a concept id.
    """
    mode = category_mode(category)
    if mode not in ("controlled", "hybrid"):
        return None

    needle = (surface or "").strip().casefold()
    if not needle:
        return None

    for row in ontology.rows_for_category(category):
        labels = [row.entity]
        if row.optional_labels:
            for sep in (";", ","):
                labels.extend(
                    part.strip()
                    for part in row.optional_labels.split(sep)
                    if part.strip()
                )
        for label in labels:
            if label.strip().casefold() == needle:
                # Use the canonical ontology entity label for the id.
                return concept_entity_id(category, row.entity)
    return None


def map_category_stream(
    *,
    document_id: str,
    country: str,
    entity_category: str,
    mentions_by_chunk: Mapping[str, Sequence[Mapping[str, Any]]],
    chunk_meta: Mapping[str, Mapping[str, Any]],
    ontology: Ontology,
    prompt_id: str,
    prompt_rendered: str,
    prompt_fingerprint: str,
    caller: Any,
    model: str,
    reasoning_effort: str,
    administrative_levels: Sequence[str],
    source_language: str,
    output_language: str,
    project_context_fingerprint: str,
    locale_fingerprint: str,
    ontology_fingerprint: str,
    input_table_version: str,
    debug: bool = False,
) -> tuple[list[dict], list[dict], list[dict]]:
    """Map mentions for one document and one entity category.

    Takes mentions grouped by chunk id and chunk metadata for this stream.
    Processes chunks in page, then character start, then chunk id order.
    Identity memory is created here and chains only inside this stream.

    Returns mapping row dicts, memory row dicts, and optional debug rows.
    """
    from rsrs.linkkg.pipeline import (
        mapping_to_row,
        memory_to_row,
        parse_mappings_payload,
    )
    from rsrs.linkkg.provenance import build_provenance

    mode = category_mode(entity_category)
    ontology_entities = [
        {
            "entity_sub_category": r.entity_sub_category,
            "entity": r.entity,
            "optional_labels": r.optional_labels,
            "optional_definition": r.optional_definition,
        }
        for r in ontology.rows_for_category(entity_category)
    ]
    memory = IdentityMemory(
        country=country,
        document_id=document_id,
        entity_category=entity_category,
        processing_mode=mode,
        ontology_fingerprint=ontology_fingerprint,
        prompt_fingerprint=prompt_fingerprint,
        model=model,
        reasoning_effort=reasoning_effort,
        version="",
        entities=(),
        after_chunk_id=None,
    )
    chunk_ids = sorted(
        mentions_by_chunk.keys(),
        key=lambda cid: (
            chunk_meta.get(cid, {}).get("page_start") or 0,
            chunk_meta.get(cid, {}).get("chunk_char_start") or 0,
            cid,
        ),
    )
    print(
        f"Mapping {document_id} category {entity_category!r}: "
        f"{len(chunk_ids)} chunks with mentions"
    )
    mapping_rows: list[dict] = []
    memory_rows: list[dict] = []
    debug_rows: list[dict] = []
    for chunk_id in chunk_ids:
        chunk_mentions = list(mentions_by_chunk[chunk_id])
        meta = chunk_meta.get(chunk_id) or {}
        mentions_payload = []
        for m in chunk_mentions:
            mentions_payload.append(
                {
                    "mention_id": m["mention_id"],
                    "surface_text": m["surface_text"],
                    "char_start": m["char_start"],
                    "char_end": m["char_end"],
                    "entity_category": m["entity_category"],
                    "entity_sub_category": m["entity_sub_category"],
                    "processing_mode": m["processing_mode"],
                    "mention_kind": m.get("mention_kind") or "",
                    "description": m.get("description") or "",
                    "confidence": m.get("confidence"),
                    "candidate_concept_id": m.get("candidate_concept_id"),
                }
            )
        memory_payload = {
            "version": memory.version,
            "entities": [asdict(e) for e in memory.entities],
            "after_chunk_id": memory.after_chunk_id,
        }
        user_payload = {
            "chunk_id": chunk_id,
            "document_id": document_id,
            "country": meta.get("country") or country,
            "chunk_text": meta.get("chunk_text") or "",
            "entity_category": entity_category,
            "processing_mode": mode,
            "mentions": mentions_payload,
            "identity_memory": memory_payload,
            "ontology_entities": ontology_entities,
            "administrative_levels": list(administrative_levels),
            "source_language": source_language,
            "output_language": output_language,
        }
        defaults = build_provenance(
            prompt_id=prompt_id,
            prompt_fingerprint=prompt_fingerprint,
            project_context_fingerprint=project_context_fingerprint,
            locale_fingerprint=locale_fingerprint,
            model=model,
            reasoning_effort=reasoning_effort,
            ontology_fingerprint=ontology_fingerprint,
            predicate_fingerprint="",
            input_table_version=input_table_version,
            memory_version=memory.version or None,
        )
        raw = caller.complete_json(
            prompt_rendered,
            json.dumps(user_payload, ensure_ascii=False),
            model=model,
            reasoning_effort=reasoning_effort,
        )
        if debug:
            debug_rows.append(
                {
                    "chunk_id": chunk_id,
                    "document_id": document_id,
                    "entity_category": entity_category,
                    "prompt_id": prompt_id,
                    "mentions": mentions_payload,
                    "identity_memory": memory_payload,
                    "raw_response": raw,
                }
            )
        mappings, entities = parse_mappings_payload(
            raw,
            defaults=defaults,
            memory_version=memory.version or "",
        )
        if mode in ("controlled", "hybrid"):
            by_mid = {m["mention_id"]: m for m in chunk_mentions}
            fixed_mappings = []
            for mp in mappings:
                if mp.status == "mapped" and mp.canonical_entity_id:
                    fixed_mappings.append(mp)
                    continue
                surface = (by_mid.get(mp.mention_id) or {}).get("surface_text") or ""
                concept_id = normalize_concept(
                    surface, ontology=ontology, category=entity_category
                )
                if concept_id:
                    fixed_mappings.append(
                        replace(
                            mp,
                            status="mapped",
                            canonical_entity_id=concept_id,
                        )
                    )
                else:
                    fixed_mappings.append(mp)
            mappings = fixed_mappings

        memory = update_memory(
            memory, mappings, entities, after_chunk_id=chunk_id
        )
        for mp in mappings:
            mapping_rows.append(
                mapping_to_row(
                    mp,
                    chunk_id=chunk_id,
                    document_id=document_id,
                    entity_category=entity_category,
                )
            )
        memory_rows.append(memory_to_row(memory))
    return mapping_rows, memory_rows, debug_rows
