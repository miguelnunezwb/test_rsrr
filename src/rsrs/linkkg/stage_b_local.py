"""Local identity rules for Stage B.

These rules decide what they can with code. Only the unclear cases go to a
model, and then with a short candidate list.

Decision order for one mention:

1. A controlled concept maps to its ontology concept id.
2. An exact full name that matches one compatible entity maps to it.
3. A full name from the source with no similar candidate becomes a new entity.
4. An acronym with one defined expansion maps to that expansion.

These cases go to the shortlist instead:

- an acronym with two or more defined expansions
- an acronym with no definition but with candidates
- a generic phrase such as ``la Direction``
- a name that is similar to a known entity

Roles and institutions stay apart. ``Chef de Cellule`` never matches
``Cellule``.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Mapping, Optional, Sequence

from rsrs.linkkg.name_match import (
    SIMILAR_THRESHOLD,
    AcronymIndex,
    acronym_key,
    is_acronym_like,
    is_generic_phrase,
    name_key,
    needs_document_scope,
    similarity,
    split_name_and_acronym,
    stable_entity_id,
    strip_leading_article,
    text_key,
    type_bucket,
)
from rsrs.linkkg.ontology import Ontology, category_mode
from rsrs.linkkg.provenance import concept_entity_id
from rsrs.linkkg.records import CanonicalEntity, Provenance

DECISION_EXISTING = "existing_entity"
DECISION_NEW = "new_entity"
DECISION_UNRESOLVED = "unresolved"
SOURCE_RULE = "rule"
SOURCE_MODEL = "model"

SHORTLIST_SIZE = 5
FALLBACK_SIZE = 25


@dataclass(frozen=True)
class Known:
    """One entity the stream can match against.

    Built from memory entities and, optionally, entities from other documents
    in the same country.
    """

    entity: CanonicalEntity
    bucket: str
    name_key: str
    alias_keys: frozenset[str]
    acronyms: frozenset[str]
    evidence: str = ""

    @classmethod
    def of(cls, entity: CanonicalEntity, evidence: str = "") -> "Known":
        """Build a :class:`Known` from a canonical entity."""
        alias_keys: set[str] = set()
        acronyms: set[str] = set()
        for alias in entity.aliases:
            akey = acronym_key(alias)
            if akey:
                acronyms.add(akey)
            elif not is_generic_phrase(alias):
                alias_keys.add(name_key(alias))
        own = acronym_key(entity.canonical_name)
        if own:
            acronyms.add(own)
        return cls(
            entity=entity,
            bucket=type_bucket(entity.entity_category, entity.entity_sub_category),
            name_key=name_key(entity.canonical_name),
            alias_keys=frozenset(alias_keys),
            acronyms=frozenset(acronyms),
            evidence=evidence,
        )

    def score(self, text: str) -> float:
        """Return the best similarity between a name and this entity's names."""
        best = similarity(text, self.entity.canonical_name)
        for alias in self.entity.aliases:
            if not acronym_key(alias):
                best = max(best, similarity(text, alias))
        return best


class Registry:
    """The entities visible to one stream at one point in time."""

    def __init__(self, known: Sequence[Known] = ()) -> None:
        self.by_id: dict[str, Known] = {}
        for k in known:
            self.by_id[k.entity.entity_id] = k

    def add(self, known: Known) -> None:
        """Add or replace one entity."""
        self.by_id[known.entity.entity_id] = known

    def compatible(self, bucket: str) -> list[Known]:
        """Return entities in one identity bucket, in a stable order."""
        return sorted(
            (k for k in self.by_id.values() if k.bucket == bucket),
            key=lambda k: k.entity.entity_id,
        )

    def exact(self, nkey: str, bucket: str) -> list[Known]:
        """Return compatible entities whose name or non-acronym alias matches."""
        return [
            k
            for k in self.compatible(bucket)
            if k.name_key == nkey or nkey in k.alias_keys
        ]

    def by_acronym(self, akey: str, bucket: str) -> list[Known]:
        """Return compatible entities that carry this acronym key."""
        return [k for k in self.compatible(bucket) if akey in k.acronyms]

    def similar(self, text: str, bucket: str, *, limit: int, minimum: float = 0.0) -> list[tuple[float, Known]]:
        """Return the best compatible matches for a name, best first."""
        scored = [(k.score(text), k) for k in self.compatible(bucket)]
        scored = [(s, k) for s, k in scored if s >= minimum and s > 0.0]
        scored.sort(key=lambda sk: (-sk[0], sk[1].entity.entity_id))
        return scored[:limit]


@dataclass
class StreamContext:
    """Fixed facts for one document and category stream."""

    country: str
    document_id: str
    entity_category: str
    ontology: Ontology
    acronyms: AcronymIndex
    make_provenance: Any  # callable(chunk_id) -> Provenance
    mode: str = "identity"


@dataclass
class Decision:
    """The outcome for one mention.

    ``status`` is ``mapped`` or ``unresolved``. ``entity`` is a new entity to
    add to memory. ``touch`` is an existing entity that gains an alias or a
    source chunk.
    """

    mention_id: str
    status: str
    kind: str
    source: str
    evidence: str
    entity_id: Optional[str] = None
    confidence: float = 0.9
    entity: Optional[CanonicalEntity] = None
    touch: Optional[CanonicalEntity] = None


@dataclass
class NeedsModel:
    """A mention that needs a model choice among candidates."""

    mention: Mapping[str, Any]
    candidates: list[Known]
    reason: str


def _mention_text(m: Mapping[str, Any]) -> str:
    return str(m.get("surface_text") or "").strip()


def _concept_entity(m: Mapping[str, Any], ctx: StreamContext, chunk_id: str) -> Optional[CanonicalEntity]:
    """Build the controlled concept entity for a mention, or return None."""
    label = str(m.get("ontology_entity") or "").strip()
    rows = ctx.ontology.rows_for_type(ctx.entity_category, label) if label else ()
    if not rows:
        wanted = str(m.get("candidate_concept_id") or "")
        rows = tuple(
            r
            for r in ctx.ontology.rows_for_category(ctx.entity_category)
            if wanted and concept_entity_id(ctx.entity_category, r.entity) == wanted
        )
    if not rows:
        from rsrs.linkkg.stage_b import normalize_concept

        cid = normalize_concept(_mention_text(m), ontology=ctx.ontology, category=ctx.entity_category)
        rows = tuple(
            r
            for r in ctx.ontology.rows_for_category(ctx.entity_category)
            if cid and concept_entity_id(ctx.entity_category, r.entity) == cid
        )
    if not rows:
        return None
    row = rows[0]
    return CanonicalEntity(
        entity_id=concept_entity_id(ctx.entity_category, row.entity),
        canonical_name=row.entity,
        entity_category=ctx.entity_category,
        entity_sub_category=row.entity_sub_category,
        processing_mode=ctx.mode,
        node_origin="controlled_ontology",
        aliases=(),
        description="",
        status="confirmed",
        source_mention_ids=(),
        source_chunk_ids=(chunk_id,),
        memory_version="",
        provenance=ctx.make_provenance(chunk_id),
        country=None,
        administrative_level=None,
    )


def _alias_list(canonical: str, *printed: str) -> tuple[str, ...]:
    """Return printed alternate names that differ from the canonical name."""
    seen: dict[str, None] = {}
    ckey = name_key(canonical)
    for text in printed:
        value = (text or "").strip()
        if not value or is_generic_phrase(value):
            continue
        if name_key(value) == ckey and not is_acronym_like(value):
            continue
        seen.setdefault(value, None)
    return tuple(seen)


def make_new_entity(
    m: Mapping[str, Any],
    full_name: str,
    ctx: StreamContext,
    chunk_id: str,
    *,
    extra_aliases: Sequence[str] = (),
) -> CanonicalEntity:
    """Mint a new entity from the first attested full name.

    The display name is the printed name without a leading article. The id
    comes from :func:`stable_entity_id`. A name with an administrative level
    and no place name gets an id scoped to this document. Acronyms defined
    for this name in the document become aliases, each as printed.
    """
    display = strip_leading_article(full_name)
    bucket = type_bucket(str(m.get("entity_category") or ctx.entity_category), str(m.get("entity_sub_category") or ""))
    scoped = ctx.document_id if needs_document_scope(display) else None
    eid = stable_entity_id(
        country=ctx.country,
        entity_category=ctx.entity_category,
        bucket=bucket,
        full_name=display,
        document_id=scoped,
    )
    acronyms = ctx.acronyms.acronyms_for_name(name_key(display))
    aliases = _alias_list(display, *acronyms, *extra_aliases)
    return CanonicalEntity(
        entity_id=eid,
        canonical_name=display,
        entity_category=ctx.entity_category,
        entity_sub_category=str(m.get("entity_sub_category") or ""),
        processing_mode=ctx.mode,
        node_origin="extracted_instance",
        aliases=aliases,
        description="",
        status="provisional",
        source_mention_ids=(),
        source_chunk_ids=(chunk_id,),
        memory_version="",
        provenance=ctx.make_provenance(chunk_id),
        country=ctx.country or None,
        administrative_level=None,
    )


def touch_entity(known: Known, chunk_id: str, *printed: str) -> CanonicalEntity:
    """Return a copy of an entity that adds aliases and one source chunk.

    The canonical name stays the same, so memory merging never renames it.
    """
    ent = known.entity
    extra = _alias_list(ent.canonical_name, *printed)
    return replace(
        ent,
        aliases=tuple(dict.fromkeys((*ent.aliases, *extra))),
        source_mention_ids=(),
        source_chunk_ids=(chunk_id,),
    )


def shortlist(
    registry: Registry,
    text: str,
    bucket: str,
    *,
    limit: int,
    priority: Sequence[Known] = (),
) -> list[Known]:
    """Return up to ``limit`` candidates: priority entries first, then by similarity."""
    out: list[Known] = []
    seen: set[str] = set()
    for k in priority:
        if k.entity.entity_id not in seen:
            out.append(k)
            seen.add(k.entity.entity_id)
    for _score, k in registry.similar(text, bucket, limit=limit * 3):
        if len(out) >= limit:
            break
        if k.entity.entity_id not in seen:
            out.append(k)
            seen.add(k.entity.entity_id)
    return out[:limit]


def classify_mention(
    m: Mapping[str, Any],
    ctx: StreamContext,
    registry: Registry,
    chunk_id: str,
) -> Decision | NeedsModel:
    """Decide one mention with local rules, or ask for a model choice.

    Takes a mention row, the stream context, the current registry, and the
    chunk id. Returns a :class:`Decision` when rules settle the mention. Returns
    :class:`NeedsModel` with a short candidate list when they do not.
    """
    mid = str(m["mention_id"])
    surface = _mention_text(m)

    # 1. Controlled concepts never need a model.
    if ctx.mode in ("controlled", "hybrid"):
        concept = _concept_entity(m, ctx, chunk_id)
        if concept is not None:
            known = registry.by_id.get(concept.entity_id)
            return Decision(
                mid,
                "mapped",
                DECISION_EXISTING,
                SOURCE_RULE,
                "controlled_concept",
                entity_id=concept.entity_id,
                confidence=1.0,
                entity=None if known else concept,
                touch=touch_entity(known, chunk_id) if known else None,
            )
        if ctx.mode == "controlled":
            return Decision(mid, "unresolved", DECISION_UNRESOLVED, SOURCE_RULE, "no_matching_concept", confidence=0.0)

    category = str(m.get("entity_category") or ctx.entity_category)
    bucket = type_bucket(category, str(m.get("entity_sub_category") or ""))
    name_part, acr_part = split_name_and_acronym(surface)
    akey = acronym_key(surface)
    nkey = name_key(name_part)

    # 4. Acronyms.
    if akey:
        defs = ctx.acronyms.expansions(akey)
        if len(defs) == 1:
            d = defs[0]
            hits = registry.exact(d.full_name_key, bucket)
            if len(hits) == 1:
                return Decision(
                    mid, "mapped", DECISION_EXISTING, SOURCE_RULE, "acronym_defined",
                    entity_id=hits[0].entity.entity_id, confidence=0.95,
                    touch=touch_entity(hits[0], chunk_id, surface),
                )
            if not hits:
                near = registry.similar(d.full_name, bucket, limit=1, minimum=SIMILAR_THRESHOLD)
                if not near:
                    ent = make_new_entity(m, d.full_name, ctx, chunk_id, extra_aliases=(surface,))
                    return Decision(
                        mid, "mapped", DECISION_NEW, SOURCE_RULE, "acronym_defined",
                        entity_id=ent.entity_id, confidence=0.95, entity=ent,
                    )
            cands = shortlist(registry, d.full_name, bucket, limit=SHORTLIST_SIZE)
            return NeedsModel(m, cands, "acronym_definition_has_similar_entities")
        if len(defs) >= 2:
            prio = [k for d in defs for k in registry.exact(d.full_name_key, bucket)]
            prio += registry.by_acronym(akey, bucket)
            cands = shortlist(registry, surface, bucket, limit=SHORTLIST_SIZE, priority=prio)
            return NeedsModel(m, cands, "ambiguous_acronym")
        matches = registry.by_acronym(akey, bucket)
        if len(matches) == 1:
            return Decision(
                mid, "mapped", DECISION_EXISTING, SOURCE_RULE, "acronym_unique_in_registry",
                entity_id=matches[0].entity.entity_id, confidence=0.9,
                touch=touch_entity(matches[0], chunk_id, surface),
            )
        if len(matches) >= 2:
            return NeedsModel(m, shortlist(registry, surface, bucket, limit=SHORTLIST_SIZE, priority=matches), "acronym_matches_several_entities")
        return Decision(mid, "unresolved", DECISION_UNRESOLVED, SOURCE_RULE, "acronym_without_definition_or_candidate", confidence=0.0)

    # Generic phrases such as "la Direction" name a kind of body, not one body.
    if bucket != "role" and is_generic_phrase(name_part):
        cands = shortlist(registry, name_part, bucket, limit=SHORTLIST_SIZE)
        if not cands:
            return Decision(mid, "unresolved", DECISION_UNRESOLVED, SOURCE_RULE, "generic_phrase_without_candidate", confidence=0.0)
        return NeedsModel(m, cands, "generic_phrase")

    # 2. An exact full name that matches one compatible entity.
    hits = registry.exact(nkey, bucket)
    printed = [surface] + ([acr_part] if acr_part else [])
    if len(hits) == 1:
        return Decision(
            mid, "mapped", DECISION_EXISTING, SOURCE_RULE, "exact_name",
            entity_id=hits[0].entity.entity_id, confidence=0.98,
            touch=touch_entity(hits[0], chunk_id, *printed),
        )
    if len(hits) > 1:
        return NeedsModel(m, shortlist(registry, name_part, bucket, limit=SHORTLIST_SIZE, priority=hits), "name_matches_several_entities")

    # 3. A full name from the source with no similar candidate.
    near = registry.similar(name_part, bucket, limit=SHORTLIST_SIZE, minimum=SIMILAR_THRESHOLD)
    if not near:
        ent = make_new_entity(m, name_part, ctx, chunk_id, extra_aliases=(acr_part,) if acr_part else ())
        # The same id may already be known (for example from another document).
        known = registry.by_id.get(ent.entity_id)
        if known is not None:
            return Decision(
                mid, "mapped", DECISION_EXISTING, SOURCE_RULE, "same_stable_id",
                entity_id=ent.entity_id, confidence=0.98,
                touch=touch_entity(known, chunk_id, *printed),
            )
        return Decision(
            mid, "mapped", DECISION_NEW, SOURCE_RULE, "attested_full_name",
            entity_id=ent.entity_id, confidence=0.9, entity=ent,
        )
    return NeedsModel(m, [k for _s, k in near], "similar_name")
