"""Cross-document entity consolidation.

Merges document-scoped canonical entities when strong identity evidence
exists. Uses conservative rules to avoid weak alias-only merges.
"""

from __future__ import annotations

from collections.abc import Iterable

from rsrs.linkkg.records import CanonicalEntity

_ROLE_SUBCATEGORY = "individual role"
_INSTITUTION_SUBCATEGORY = "institution or public body"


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


def _looks_like_acronym(text: str) -> bool:
    """Return True when text looks like a short acronym or initialism."""
    compact = (text or "").strip()
    if not compact or " " in compact:
        return False
    letters = [c for c in compact if c.isalpha()]
    if len(letters) < 2 or len(letters) > 12:
        return False
    # Most letters must be uppercase. Digits and punctuation are allowed.
    upper = sum(1 for c in letters if c.isupper())
    return upper >= max(2, (len(letters) + 1) // 2)


def _same_country(
    a: CanonicalEntity,
    b: CanonicalEntity,
    *,
    require_same_country: bool,
) -> bool:
    """Return True when two entities pass the country match rule."""
    if not require_same_country:
        return True
    ca, cb = (a.country or ""), (b.country or "")
    if not ca and not cb:
        return True
    return ca == cb


def _confirmed_acronym_link(a: CanonicalEntity, b: CanonicalEntity) -> bool:
    """Return True when confirmed acronym evidence links two entities."""
    if a.entity_category != b.entity_category:
        return False
    # At least one entity must have confirmed status.
    if a.status != "confirmed" and b.status != "confirmed":
        return False

    a_name = (a.canonical_name or "").strip()
    b_name = (b.canonical_name or "").strip()
    if not a_name or not b_name or a_name == b_name:
        return False

    a_aliases = {(x or "").strip() for x in a.aliases}
    b_aliases = {(x or "").strip() for x in b.aliases}

    # Match when one name is an acronym and the other lists it as an alias.
    if _looks_like_acronym(b_name) and b_name in a_aliases:
        return True
    if _looks_like_acronym(a_name) and a_name in b_aliases:
        return True
    if _looks_like_acronym(a_name) and b_name in a_aliases:
        return True
    if _looks_like_acronym(b_name) and a_name in b_aliases:
        return True
    return False


def _pair_key(left: str, right: str) -> frozenset[str]:
    return frozenset((left, right))


def _merge_group(
    group: list[CanonicalEntity],
    *,
    first_seen: dict[str, int],
) -> CanonicalEntity:
    """Merge a group of entities into one survivor record.

    Takes a group list and a first-seen index map. Returns one
    :class:`CanonicalEntity`. Keeps the earliest entity id and unions
    aliases, mention ids, and chunk ids.
    """
    primary = min(group, key=lambda e: first_seen[e.entity_id])
    aliases: list[str] = []
    mention_ids: list[str] = []
    chunk_ids: list[str] = []

    for e in sorted(group, key=lambda ent: first_seen[ent.entity_id]):
        for a in e.aliases:
            if a and a not in aliases:
                aliases.append(a)
        if (
            e.canonical_name
            and e.canonical_name != primary.canonical_name
            and e.canonical_name not in aliases
        ):
            aliases.append(e.canonical_name)
        for mid in e.source_mention_ids:
            if mid not in mention_ids:
                mention_ids.append(mid)
        for cid in e.source_chunk_ids:
            if cid not in chunk_ids:
                chunk_ids.append(cid)

    return CanonicalEntity(
        entity_id=primary.entity_id,
        canonical_name=primary.canonical_name,
        entity_category=primary.entity_category,
        entity_sub_category=primary.entity_sub_category,
        processing_mode=primary.processing_mode,
        node_origin=primary.node_origin,
        aliases=tuple(aliases),
        description=primary.description,
        status=primary.status,
        source_mention_ids=tuple(mention_ids),
        source_chunk_ids=tuple(chunk_ids),
        memory_version=primary.memory_version,
        provenance=primary.provenance,
        country=primary.country,
        administrative_level=primary.administrative_level,
    )


def consolidate_cross_document(
    entities: list[CanonicalEntity],
    *,
    require_same_country: bool = True,
    confirmed_acronym_pairs: Iterable[tuple[str, str]] = (),
    explicit_identity_pairs: Iterable[tuple[str, str]] = (),
) -> list[CanonicalEntity]:
    """Merge document-scoped entities with strong identity evidence.

    Takes an entity list and optional country and identity pair settings.
    Returns a consolidated entity list sorted by country and category.

    Merges when entities share an id, share an exact canonical name in the
    same category, or have confirmed acronym or explicit identity links.
    Role and institution entities never merge. Weak alias-only overlap never
    triggers a merge. The earliest entity id in input order survives.
    """
    if not entities:
        return []

    acronym_links = {_pair_key(a, b) for a, b in confirmed_acronym_pairs if a and b}
    identity_links = {
        _pair_key(a, b) for a, b in explicit_identity_pairs if a and b
    }

    n = len(entities)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri == rj:
            return
        # Earlier input index wins as the group root.
        if ri < rj:
            parent[rj] = ri
        else:
            parent[ri] = rj

    first_seen: dict[str, int] = {}
    for idx, ent in enumerate(entities):
        first_seen.setdefault(ent.entity_id, idx)

    for i, a in enumerate(entities):
        for j in range(i + 1, n):
            b = entities[j]
            if a.entity_category != b.entity_category:
                continue
            if _role_institution_conflict(a, b):
                continue
            if not _same_country(a, b, require_same_country=require_same_country):
                continue

            linked = False
            if a.entity_id == b.entity_id:
                linked = True
            elif a.canonical_name and a.canonical_name == b.canonical_name:
                linked = True
            elif _pair_key(a.entity_id, b.entity_id) in identity_links:
                linked = True
            elif _pair_key(a.entity_id, b.entity_id) in acronym_links:
                linked = True
            elif _confirmed_acronym_link(a, b):
                linked = True

            if linked:
                union(i, j)

    groups: dict[int, list[CanonicalEntity]] = {}
    for idx, ent in enumerate(entities):
        groups.setdefault(find(idx), []).append(ent)

    merged = [_merge_group(group, first_seen=first_seen) for group in groups.values()]
    merged.sort(key=lambda e: (e.country or "", e.entity_category, e.entity_id))
    return merged
