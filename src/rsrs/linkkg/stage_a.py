"""Stage A mention detection.

Builds LLM request payloads from chunks and validates returned mentions.
Stage A finds entity surface spans in chunk text before mapping in Stage B.
"""

from __future__ import annotations

import unicodedata
from collections import Counter
from dataclasses import replace
from typing import MutableMapping, Optional, Sequence

from rsrs.linkkg.config import ProjectProfile
from rsrs.linkkg.ontology import Ontology, category_mode, stage_a_prompt_id
from rsrs.linkkg.provenance import build_provenance, mention_id as make_mention_id
from rsrs.linkkg.records import Mention, Provenance, StageARequest

# Fold curly/smart quotes to ASCII before span equality checks.
_SPAN_QUOTE_TRANSLATION = str.maketrans(
    {
        "\u2018": "'",  # left single quotation mark
        "\u2019": "'",  # right single quotation mark
        "\u201a": "'",  # single low-9 quotation mark
        "\u201b": "'",  # single high-reversed-9 quotation mark
        "\u2032": "'",  # prime
        "\u201c": '"',  # left double quotation mark
        "\u201d": '"',  # right double quotation mark
        "\u201e": '"',  # double low-9 quotation mark
        "\u201f": '"',  # double high-reversed-9 quotation mark
        "\u2033": '"',  # double prime
    }
)


def normalize_span_text(text: str) -> str:
    """Normalize text for Stage A span equality checks.

    Applies Unicode NFC, then folds curly/smart apostrophes and quotes to
    ASCII. Does not change letters, spaces, or offsets.
    """
    return unicodedata.normalize("NFC", text).translate(_SPAN_QUOTE_TRANSLATION)


def locate_surface_in_chunk(
    surface_text: str,
    chunk_text: str,
    *,
    hint_start: Optional[int] = None,
) -> Optional[tuple[int, int]]:
    """Find ``surface_text`` in ``chunk_text`` without trusting model offsets.

    Takes the surface string, the chunk text, and an optional start hint.
    Returns ``(char_start, char_end)`` on the original chunk, or ``None``.

    Matches after :func:`normalize_span_text`. When several matches exist,
    picks the one whose start is closest to ``hint_start``. Used by
    :func:`validate_mentions` to repair bad model character offsets.
    """
    if not surface_text or not chunk_text:
        return None
    norm_chunk = normalize_span_text(chunk_text)
    norm_surface = normalize_span_text(surface_text)
    if not norm_surface:
        return None

    # Map each NFC+fold index back to an original chunk index.
    orig_at_norm: list[int] = []
    built: list[str] = []
    for idx, char in enumerate(chunk_text):
        folded = normalize_span_text(char)
        if not folded:
            continue
        for _ in folded:
            orig_at_norm.append(idx)
            built.append(folded)
    built_text = "".join(built)
    if built_text != norm_chunk:
        # Fallback: search normalized strings and approximate with find.
        positions = _all_find(norm_chunk, norm_surface)
        if not positions:
            return None
        start_n = _closest(positions, hint_start)
        end_n = start_n + len(norm_surface)
        return start_n, min(end_n, len(chunk_text))

    positions = _all_find(built_text, norm_surface)
    if not positions:
        return None
    start_n = _closest(positions, hint_start)
    end_n = start_n + len(norm_surface) - 1
    if start_n >= len(orig_at_norm) or end_n >= len(orig_at_norm):
        return None
    start = orig_at_norm[start_n]
    end = orig_at_norm[end_n] + 1
    return start, end


def build_stage_a_request(
    *,
    chunk: dict,
    entity_category: str,
    ontology: Ontology,
    project_profile: ProjectProfile,
    provenance_base: Provenance,
) -> StageARequest:
    """Build a Stage A request for one chunk and entity category.

    Takes a chunk dict, entity category, ontology, project profile, and
    provenance base. Returns a :class:`StageARequest` with prompt id, user
    payload, and provenance.

    Selects the category prompt via :func:`stage_a_prompt_id`. Raises
    ``ValueError`` when the category has no Stage A prompt (categories 10
    and 12) or is absent from the ontology.
    """
    prompt_id = stage_a_prompt_id(entity_category)
    mode = category_mode(entity_category)
    cat_rows = ontology.rows_for_category(entity_category)
    if not cat_rows:
        raise ValueError(
            f"Entity category not present in ontology: {entity_category!r}"
        )

    sub_categories = tuple(
        dict.fromkeys(r.entity_sub_category for r in cat_rows)
    )
    entities = [
        {
            "entity_sub_category": r.entity_sub_category,
            "entity": r.entity,
            "optional_labels": r.optional_labels,
            "optional_definition": r.optional_definition,
        }
        for r in cat_rows
    ]

    chunk_id = str(chunk.get("chunk_id") or "")
    document_id = str(chunk.get("document_id") or "")
    user_payload = {
        "chunk_id": chunk_id,
        "document_id": document_id,
        "country": chunk.get("country", ""),
        "source_title": chunk.get("source_title", ""),
        "page_start": chunk.get("page_start"),
        "chunk_order": chunk.get("chunk_order"),
        "chunk_char_start": chunk.get("chunk_char_start"),
        "chunk_text": chunk.get("chunk_text", ""),
        "entity_category": entity_category,
        "processing_mode": mode,
        "allowed_sub_categories": list(sub_categories),
        "ontology_entities": entities,
        "administrative_levels": list(project_profile.administrative_levels),
        "source_language": project_profile.source_language,
        "output_language": project_profile.output_language,
        "locale_component": project_profile.locale_component,
        "project_name": project_profile.project_name,
        "ontology_fingerprint": ontology.fingerprint,
    }

    provenance = build_provenance(
        prompt_id=prompt_id,
        prompt_fingerprint=provenance_base.prompt_fingerprint,
        project_context_fingerprint=provenance_base.project_context_fingerprint,
        locale_fingerprint=provenance_base.locale_fingerprint,
        model=provenance_base.model,
        reasoning_effort=provenance_base.reasoning_effort,
        ontology_fingerprint=ontology.fingerprint
        or provenance_base.ontology_fingerprint,
        predicate_fingerprint=provenance_base.predicate_fingerprint,
        input_table_version=provenance_base.input_table_version,
        memory_version=provenance_base.memory_version,
    )

    return StageARequest(
        prompt_id=prompt_id,
        entity_category=entity_category,
        processing_mode=mode,
        chunk_id=chunk_id,
        document_id=document_id,
        user_payload=user_payload,
        provenance=provenance,
        allowed_sub_categories=sub_categories,
    )


def validate_mentions(
    mentions: list[Mention],
    chunk_text: str,
    ontology: Ontology,
    *,
    reject_counts: Optional[MutableMapping[str, int]] = None,
) -> list[Mention]:
    """Filter mentions that pass span, ontology, and mode checks.

    Takes a mention list, chunk text, and ontology. Returns accepted
    mentions.

    Drops property (10) and excluded (12) categories. Prefers model
    ``char_start`` / ``char_end`` when
    ``chunk_text[char_start:char_end]`` matches ``surface_text`` after NFC
    and quote folding. When offsets miss, searches for the surface in the
    chunk and rewrites offsets. Drops the mention only when the surface is
    not found. Requires valid category and subcategory pairs with a matching
    processing mode. Fixes ``mention_id`` when it does not match the
    deterministic id.

    When *reject_counts* is provided, increments reason keys such as
    ``bad_category``, ``excluded_mode``, ``mode_mismatch``, ``bad_pair``,
    and ``bad_span``. Recovered offsets increment ``span_recovered``.
    """
    counts: Counter[str] = Counter()
    accepted: list[Mention] = []
    for m in mentions:
        try:
            mode = category_mode(m.entity_category)
        except ValueError:
            counts["bad_category"] += 1
            continue
        if mode in ("property", "excluded"):
            counts["excluded_mode"] += 1
            continue
        if mode != m.processing_mode:
            counts["mode_mismatch"] += 1
            continue
        if not ontology.has_pair(m.entity_category, m.entity_sub_category):
            counts["bad_pair"] += 1
            continue

        offsets_ok = (
            0 <= m.char_start < m.char_end <= len(chunk_text)
            and normalize_span_text(chunk_text[m.char_start : m.char_end])
            == normalize_span_text(m.surface_text)
        )
        if not offsets_ok:
            found = locate_surface_in_chunk(
                m.surface_text,
                chunk_text,
                hint_start=m.char_start if m.char_start >= 0 else None,
            )
            if found is None:
                counts["bad_span"] += 1
                continue
            start, end = found
            m = replace(m, char_start=start, char_end=end)
            counts["span_recovered"] += 1

        expected_id = make_mention_id(
            m.chunk_id, m.char_start, m.char_end, m.surface_text
        )
        if m.mention_id != expected_id:
            m = replace(m, mention_id=expected_id)
        accepted.append(m)
    if reject_counts is not None:
        for key, value in counts.items():
            reject_counts[key] = reject_counts.get(key, 0) + value
    return accepted


def _all_find(haystack: str, needle: str) -> list[int]:
    if not needle:
        return []
    out: list[int] = []
    start = 0
    while True:
        idx = haystack.find(needle, start)
        if idx < 0:
            break
        out.append(idx)
        start = idx + 1
    return out


def _closest(positions: Sequence[int], hint: Optional[int]) -> int:
    if not positions:
        raise ValueError("positions must be non-empty")
    if hint is None:
        return positions[0]
    return min(positions, key=lambda p: abs(p - hint))


def _position_key(m: Mention) -> tuple[str, int, int]:
    """Build a position key from chunk id and character offsets.

    Takes a mention. Returns ``(chunk_id, char_start, char_end)``.

    Offsets are chunk-relative by default. Callers may pass document-absolute
    offsets after adding ``chunk_char_start``. Deduping never uses surface
    text alone.
    """
    return (m.chunk_id, m.char_start, m.char_end)


def dedupe_overlap_mentions(mentions: list[Mention]) -> list[Mention]:
    """Remove duplicate mentions at the same document position.

    Takes a mention list. Returns deduplicated mentions sorted by position.

    Position is chunk id plus character offsets. Repeated text at different
    offsets stays distinct. Exact duplicate positions keep the higher
    confidence mention. Overlapping spans in one chunk keep the longer span,
    then the higher confidence mention.
    """
    if not mentions:
        return []

    def sort_key(m: Mention) -> tuple:
        chunk_id, start, end = _position_key(m)
        return (
            chunk_id,
            start,
            -(end - start),
            -m.confidence,
            m.mention_id,
        )

    ordered = sorted(mentions, key=sort_key)
    kept: list[Mention] = []
    for m in ordered:
        m_chunk, m_start, m_end = _position_key(m)
        conflict = False
        for k in kept:
            k_chunk, k_start, k_end = _position_key(k)
            if m_chunk != k_chunk:
                continue
            if m_start == k_start and m_end == k_end:
                # Sort order already kept the better match for this span.
                conflict = True
                break
            if m_start < k_end and k_start < m_end:
                conflict = True
                break
        if not conflict:
            kept.append(m)

    kept.sort(
        key=lambda m: (
            m.chunk_id,
            m.char_start,
            m.char_end,
            m.mention_id,
        )
    )
    return kept
