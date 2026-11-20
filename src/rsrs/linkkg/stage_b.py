"""Stage B entity mapping and identity memory.

Maps mentions to canonical entities and updates per-document identity memory.
Also normalizes controlled concept surfaces to ontology entity ids.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, replace
from typing import Any, Mapping, Sequence

from rsrs.linkkg.name_match import strip_leading_article, text_key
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


def _attested_in_source(name: str, source_texts: Sequence[str]) -> bool:
    """Return True when a name appears verbatim in a source passage.

    Compares :func:`rsrs.linkkg.name_match.text_key` forms, so case, accents,
    apostrophe style, and OCR spacing do not hide a match. A name that the
    document prints is a real name, even when it contains ``et`` or a comma.
    """
    needle = text_key(strip_leading_article(name or ""))
    if not needle:
        return False
    return any(needle in text_key(text) for text in source_texts if text)


def _is_synthetic_plural(name: str, source_texts: Sequence[str]) -> bool:
    """Return True for a joined-list name that no source passage prints."""
    return _looks_like_concatenated_plural(name) and not _attested_in_source(
        name, source_texts
    )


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


def _merge_entity(
    prior: CanonicalEntity,
    incoming: CanonicalEntity,
    source_texts: Sequence[str] = (),
) -> CanonicalEntity:
    """Merge two canonical entities with the same entity id.

    Takes prior and incoming :class:`CanonicalEntity` records, and optional
    source passages. Returns one merged entity. Never collapses a role entity
    into an institution entity. A fuller name replaces the prior name unless
    it looks like a joined list that no source passage prints.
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
        and not _is_synthetic_plural(incoming.canonical_name, source_texts)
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
    source_texts: Sequence[str] = (),
) -> IdentityMemory:
    """Return updated identity memory after processing one chunk.

    Takes current memory, Stage B mappings, new entities, and the chunk id
    just processed. Returns a new :class:`IdentityMemory`.

    Merges entities by ``entity_id`` in caller list order. Keeps role and
    institution entities separate. Skips synthetic concatenated plural names.
    A name that appears verbatim in one of *source_texts* is never skipped.
    Attaches mapped mention ids from *mappings*. Unresolved mappings never
    create entities. The memory version is idempotent for the same inputs.
    """
    by_id: dict[str, CanonicalEntity] = {e.entity_id: e for e in memory.entities}

    for ent in entities:
        if _is_synthetic_plural(ent.canonical_name, source_texts):
            # Skip synthetic plural list names that no source passage prints.
            continue
        prior = by_id.get(ent.entity_id)
        if prior is None:
            by_id[ent.entity_id] = ent
            continue
        by_id[ent.entity_id] = _merge_entity(prior, ent, source_texts)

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


def _matching_aliases(known: Any, surface: str) -> list[str]:
    """Return up to three printed aliases of a candidate that fit a surface."""
    from rsrs.linkkg.name_match import acronym_key, similarity

    out: list[str] = []
    akey = acronym_key(surface)
    for alias in known.entity.aliases:
        if akey and acronym_key(alias) == akey:
            out.append(alias)
        elif not akey and similarity(surface, alias) >= 0.5:
            out.append(alias)
    return out[:3]


def _candidate_payload(known: Any, surface: str) -> dict:
    return {
        "id": known.entity.entity_id,
        "name": known.entity.canonical_name,
        "aliases": _matching_aliases(known, surface),
        "evidence": known.evidence,
    }


def _parse_model_decisions(raw: Any) -> dict[str, dict]:
    """Return ``{mention_id: decision dict}`` from a Stage B model answer.

    The answer holds ``decisions``, each with ``mention_id`` and ``choice``.
    A malformed item is ignored, so its mention ends up unresolved.
    """
    if not isinstance(raw, Mapping):
        return {}
    items = raw.get("decisions")
    if not isinstance(items, list):
        return {}
    out: dict[str, dict] = {}
    for item in items:
        if isinstance(item, Mapping) and item.get("mention_id"):
            out[str(item["mention_id"])] = dict(item)
    return out


def _confidence(value: Any, default: float = 0.7) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return default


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
    administrative_levels: Sequence[str] = (),
    source_language: str = "",
    output_language: str = "",
    project_context_fingerprint: str = "",
    locale_fingerprint: str = "",
    ontology_fingerprint: str = "",
    input_table_version: str = "",
    debug: bool = False,
    country_registry: Sequence[CanonicalEntity] = (),
    document_chunks: Sequence[Mapping[str, Any]] | None = None,
    step_number: int | None = None,
    stats: dict | None = None,
) -> tuple[list[dict], list[dict], list[dict]]:
    """Map mentions for one document and one entity category.

    Takes mentions grouped by chunk id and chunk metadata for this stream.
    Processes chunks in page, then character start, then chunk id order.
    Identity memory is created here and chains only inside this stream.

    Code decides most mentions (see :mod:`rsrs.linkkg.stage_b_local`). Only
    unclear mentions reach the model, and each gets a short candidate list
    (about 5 entities) with the French sentence and heading. A mention the
    model cannot place may ask for a registry search. Code then builds a
    wider list (about 25) and asks once more. A chunk with no unclear mentions
    makes no call.

    ``country_registry`` holds entities from other documents of the same
    country. ``document_chunks`` holds every chunk of this document (with
    ``chunk_id`` and ``chunk_text``) so acronym definitions are found even in
    chunks that have no mentions. ``stats``, when given, receives the counts
    ``model_calls``, ``rule_decisions``, and ``model_decisions``.

    Returns mapping row dicts, memory row dicts, and optional debug rows.
    """
    from rsrs.linkkg.name_match import (
        build_acronym_index,
        sentence_around,
        type_bucket,
    )
    from rsrs.linkkg.pipeline import mapping_to_row, memory_to_row
    from rsrs.linkkg.provenance import build_provenance
    from rsrs.linkkg.stage_b_local import (
        DECISION_EXISTING,
        DECISION_NEW,
        DECISION_UNRESOLVED,
        FALLBACK_SIZE,
        SOURCE_MODEL,
        Decision,
        Known,
        NeedsModel,
        Registry,
        StreamContext,
        classify_mention,
        make_new_entity,
        touch_entity,
    )

    counts = {"model_calls": 0, "rule_decisions": 0, "model_decisions": 0}
    mode = category_mode(entity_category)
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
    all_chunks = list(document_chunks) if document_chunks is not None else [
        {"chunk_id": cid, "chunk_text": (meta or {}).get("chunk_text") or ""}
        for cid, meta in chunk_meta.items()
    ]
    index = build_acronym_index((str(c["chunk_id"]), str(c.get("chunk_text") or "")) for c in all_chunks)
    source_texts = [str(c.get("chunk_text") or "") for c in all_chunks]

    def make_provenance(chunk_id: str) -> Provenance:
        return build_provenance(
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

    ctx = StreamContext(
        country=country,
        document_id=document_id,
        entity_category=entity_category,
        ontology=ontology,
        acronyms=index,
        make_provenance=make_provenance,
        mode=mode,
    )
    evidence: dict[str, str] = {}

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
        chunk_text = meta.get("chunk_text") or ""
        heading = str(meta.get("section_heading") or meta.get("heading") or "")

        in_memory = {e.entity_id for e in memory.entities}
        registry = Registry(
            [Known.of(e, evidence.get(e.entity_id, "")) for e in country_registry if e.entity_id not in in_memory]
            + [Known.of(e, evidence.get(e.entity_id, "")) for e in memory.entities]
        )

        decisions: dict[str, Decision] = {}
        pending: list[NeedsModel] = []

        def remember(decision: Decision, mention: Mapping[str, Any]) -> None:
            ent = decision.entity
            if ent is not None:
                registry.add(Known.of(ent, evidence.get(ent.entity_id, "")))
                evidence.setdefault(
                    ent.entity_id,
                    sentence_around(chunk_text, int(mention["char_start"]), int(mention["char_end"]), limit=200),
                )
            decisions[decision.mention_id] = decision

        for m in chunk_mentions:
            outcome = classify_mention(m, ctx, registry, chunk_id)
            if isinstance(outcome, NeedsModel):
                pending.append(outcome)
            else:
                counts["rule_decisions"] += 1
                remember(outcome, m)

        def ask(items: list[NeedsModel], *, registry_search: bool) -> dict[str, dict]:
            mention_payload = []
            for item in items:
                m = item.mention
                mention_payload.append(
                    {
                        "mention_id": m["mention_id"],
                        "surface_text": m["surface_text"],
                        "type": m.get("ontology_entity") or m.get("entity_sub_category") or "",
                        "sentence": sentence_around(chunk_text, int(m["char_start"]), int(m["char_end"])),
                        "why_unclear": item.reason,
                        "candidates": [_candidate_payload(k, str(m["surface_text"])) for k in item.candidates],
                    }
                )
            user_payload = {
                "chunk_id": chunk_id,
                "heading": heading,
                "entity_category": entity_category,
                "registry_search": registry_search,
                "mentions": mention_payload,
            }
            if hasattr(caller, "set_context"):
                caller.set_context(
                    stage="B",
                    step_number=step_number,
                    selection_fingerprint=ontology_fingerprint,
                    memory_version=memory.version,
                    document_id=document_id,
                    chunk_id=chunk_id,
                    entity_category=entity_category,
                )
            counts["model_calls"] += 1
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
                        "request": user_payload,
                        "identity_memory_version": memory.version,
                        "raw_response": raw,
                    }
                )
            return _parse_model_decisions(raw)

        def apply_choice(item: NeedsModel, choice: dict | None) -> bool:
            """Apply a model choice. Return True when it asks for a registry search."""
            m = item.mention
            mid = str(m["mention_id"])
            kind = str((choice or {}).get("choice") or "unresolved").strip().lower()
            conf = _confidence((choice or {}).get("confidence"))
            why = str((choice or {}).get("evidence_basis") or kind)
            if kind == "search_registry":
                return True
            if kind == "existing":
                offered = {k.entity.entity_id: k for k in item.candidates}
                known = offered.get(str((choice or {}).get("entity_id") or ""))
                if known is not None:
                    d = Decision(
                        mid, "mapped", DECISION_EXISTING, SOURCE_MODEL, why,
                        entity_id=known.entity.entity_id, confidence=conf,
                        touch=touch_entity(known, chunk_id, str(m["surface_text"])),
                    )
                    counts["model_decisions"] += 1
                    remember(d, m)
                    return False
            if kind == "new":
                from rsrs.linkkg.name_match import (
                    is_acronym_like,
                    is_generic_phrase,
                    split_name_and_acronym,
                )

                proposed = str((choice or {}).get("canonical_name") or m["surface_text"]).strip()
                proposed, _acr = split_name_and_acronym(proposed)
                ok = (
                    proposed
                    and not is_acronym_like(proposed)
                    and not is_generic_phrase(proposed)
                    and _attested_in_source(proposed, [chunk_text, str(m["surface_text"])])
                )
                if ok:
                    ent = make_new_entity(m, proposed, ctx, chunk_id, extra_aliases=(str(m["surface_text"]),))
                    known = registry.by_id.get(ent.entity_id)
                    d = Decision(
                        mid, "mapped",
                        DECISION_EXISTING if known else DECISION_NEW,
                        SOURCE_MODEL, why, entity_id=ent.entity_id, confidence=conf,
                        entity=None if known else ent,
                        touch=touch_entity(known, chunk_id, str(m["surface_text"])) if known else None,
                    )
                    counts["model_decisions"] += 1
                    remember(d, m)
                    return False
            d = Decision(mid, "unresolved", DECISION_UNRESOLVED, SOURCE_MODEL, why if choice else "model_omitted", confidence=0.0)
            counts["model_decisions"] += 1
            decisions[mid] = d
            return False

        if pending:
            answers = ask(pending, registry_search=False)
            retry: list[NeedsModel] = []
            for item in pending:
                wants_search = apply_choice(item, answers.get(str(item.mention["mention_id"])))
                if wants_search:
                    m = item.mention
                    bucket = type_bucket(
                        str(m.get("entity_category") or entity_category),
                        str(m.get("entity_sub_category") or ""),
                    )
                    wide = [k for _s, k in registry.similar(str(m["surface_text"]), bucket, limit=FALLBACK_SIZE)]
                    retry.append(NeedsModel(m, wide, "registry_search"))
            if retry:
                answers = ask(retry, registry_search=True)
                for item in retry:
                    choice = answers.get(str(item.mention["mention_id"]))
                    if apply_choice(item, choice):
                        mid = str(item.mention["mention_id"])
                        decisions[mid] = Decision(
                            mid, "unresolved", DECISION_UNRESOLVED, SOURCE_MODEL,
                            "registry_search_found_nothing", confidence=0.0,
                        )
                        counts["model_decisions"] += 1

        mappings: list[MentionMapping] = []
        entities: list[CanonicalEntity] = []
        provenance = make_provenance(chunk_id)
        for m in chunk_mentions:
            d = decisions[str(m["mention_id"])]
            if d.entity is not None:
                entities.append(d.entity)
            if d.touch is not None:
                entities.append(d.touch)
            mappings.append(
                MentionMapping(
                    mention_id=d.mention_id,
                    status=d.status,  # type: ignore[arg-type]
                    confidence=d.confidence,
                    evidence_basis=d.evidence,
                    memory_version=memory.version or "",
                    provenance=provenance,
                    canonical_entity_id=d.entity_id if d.status == "mapped" else None,
                    decision_kind=d.kind,
                    decision_source=d.source,
                )
            )

        memory = update_memory(
            memory, mappings, entities, after_chunk_id=chunk_id, source_texts=source_texts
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
    if stats is not None:
        stats.update(counts)
    return mapping_rows, memory_rows, debug_rows
