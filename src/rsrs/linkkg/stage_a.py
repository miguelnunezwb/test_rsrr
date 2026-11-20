"""Stage A mention detection.

Builds LLM request payloads from chunks and validates returned mentions.
Stage A finds entity surface spans in chunk text before mapping in Stage B.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field, replace
from typing import Callable, MutableMapping, Optional, Sequence

from rsrs.linkkg.config import ProjectProfile
from rsrs.linkkg.ontology import (
    STEP_COLUMNS,
    STEP_TO_SECTION,
    Ontology,
    OntologyRow,
    categories_for_numbers,
    category_mode,
    selection_fingerprint,
    stage_a_prompt_id,
    stage_a_supported,
)
from rsrs.linkkg.provenance import (
    build_provenance,
    concept_entity_id,
    mention_id as make_mention_id,
)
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


@dataclass(frozen=True)
class StepRoute:
    """Where a document of one writing step goes.

    ``ok`` is True when the step has an ontology column. ``section`` is the
    report section that step feeds. ``diagnostic`` explains a rejection.
    """

    step_number: Optional[int]
    ok: bool
    section: Optional[int] = None
    column: Optional[str] = None
    diagnostic: str = ""


def route_document(step_number: object) -> StepRoute:
    """Route a document by its writing step number.

    Takes the ``step_number`` value from ``silver_documents``. Returns a
    :class:`StepRoute`. A missing, blank, non-numeric, or unsupported step
    returns ``ok=False`` with a diagnostic. The caller must send no request
    for such a document.
    """
    if step_number is None or (isinstance(step_number, float) and step_number != step_number):
        return StepRoute(None, False, diagnostic="step_number is missing")
    try:
        if isinstance(step_number, float) and step_number.is_integer():
            step = int(step_number)
        else:
            step = int(str(step_number).strip())
    except (TypeError, ValueError, OverflowError):
        return StepRoute(
            None, False, diagnostic=f"step_number is not a number: {step_number!r}"
        )
    column = STEP_COLUMNS.get(step)
    if column is None:
        supported = ", ".join(str(s) for s in sorted(STEP_COLUMNS))
        return StepRoute(
            step,
            False,
            diagnostic=f"step_number {step} is not supported (supported: {supported})",
        )
    return StepRoute(step, True, section=STEP_TO_SECTION[step], column=column)


def stage_a_eligible_rows(
    ontology: Ontology,
    entity_category: str,
    step_number: Optional[int] = None,
) -> tuple[OntologyRow, ...]:
    """Return the ontology rows one Stage A request may offer.

    Takes the ontology, one category label, and a step number. A row is
    eligible when its category matches and the step flag is True. A step of
    ``None`` skips the step filter. Returns an empty tuple when the category
    has no Stage A extractor.
    """
    if not stage_a_supported(entity_category):
        return ()
    rows = ontology.rows_for_category(entity_category)
    if step_number is None:
        return tuple(rows)
    return tuple(r for r in rows if r.enabled_for_step(step_number))


def compact_type_groups(rows: Sequence[OntologyRow]) -> dict[str, list]:
    """Group eligible rows by subcategory for a compact payload.

    Takes eligible rows. Returns ``{subcategory: [type, ...]}``. A type is a
    plain name when it has no labels or definition. Otherwise it is an object
    with ``type`` and the extra fields that exist.
    """
    groups: dict[str, list] = {}
    for r in rows:
        entry: object
        if r.optional_labels or r.optional_definition:
            item = {"type": r.entity}
            if r.optional_labels:
                item["labels"] = r.optional_labels
            if r.optional_definition:
                item["definition"] = r.optional_definition
            entry = item
        else:
            entry = r.entity
        groups.setdefault(r.entity_sub_category, []).append(entry)
    return groups


# Number of adjacent chunks one Stage A request carries at most.
STAGE_A_PACK_SIZE = 4
# Version of the packed request and response format. It is part of the request key.
PACK_FORMAT_VERSION = "stage_a_pack_v1"


def order_key(chunk: dict) -> tuple:
    """Return the sort key that gives a chunk its stable document order.

    Takes a chunk dict. Returns ``(chunk_order, page_start, chunk_char_start,
    chunk_id)``. A missing or blank number sorts as 0, so the order is the
    same on every run. ``chunk_id`` is the last tie-breaker.
    """

    def num(name: str) -> int:
        value = chunk.get(name)
        if value is None or (isinstance(value, float) and value != value):
            return 0
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0

    return (
        num("chunk_order"),
        num("page_start"),
        num("chunk_char_start"),
        str(chunk.get("chunk_id") or ""),
    )


def pack_chunks(chunks: Sequence[dict], pack_size: int = STAGE_A_PACK_SIZE) -> list[list[dict]]:
    """Split chunks of one document into packs of adjacent chunks.

    Takes chunk dicts that all belong to one document, step, and category,
    and the pack size. Sorts them with :func:`order_key`, then cuts the list
    into consecutive groups of ``pack_size``. The last pack may be smaller.
    Raises ``ValueError`` when ``pack_size`` is below 1.
    """
    if pack_size < 1:
        raise ValueError(f"pack_size must be at least 1, got {pack_size}")
    ordered = sorted(chunks, key=order_key)
    return [ordered[i : i + pack_size] for i in range(0, len(ordered), pack_size)]


def build_stage_a_pack_request(
    *,
    chunks: Sequence[dict],
    entity_category: str,
    ontology: Ontology,
    project_profile: ProjectProfile,
    provenance_base: Provenance,
    step_number: Optional[int] = None,
) -> StageARequest:
    """Build one compact Stage A request for a pack of chunks.

    Takes the pack's chunk dicts in order, one entity category, the
    ontology, the project profile, and a provenance base. Pass
    ``step_number`` to offer only the types enabled for that writing step.
    ``None`` offers every type in the category.

    The payload holds the document id, the category, the eligible types
    grouped by subcategory once, and an ordered ``passages`` list with one
    ``chunk_id`` and ``chunk_text`` per chunk. Category, mode, ids, and
    subcategory are filled locally after the model answers. Raises
    ``ValueError`` when the pack is empty, the chunks come from more than
    one document, the category has no Stage A prompt (categories 10 and 12),
    is absent from the ontology, or has no eligible rows for the step.
    """
    del project_profile  # Language settings now live in the prompt text.
    if not chunks:
        raise ValueError("A Stage A pack needs at least one chunk")
    document_ids = {str(c.get("document_id") or "") for c in chunks}
    if len(document_ids) != 1:
        raise ValueError(
            f"A Stage A pack must hold one document, got {sorted(document_ids)}"
        )
    prompt_id = stage_a_prompt_id(entity_category)
    mode = category_mode(entity_category)
    if not ontology.rows_for_category(entity_category):
        raise ValueError(
            f"Entity category not present in ontology: {entity_category!r}"
        )
    rows = stage_a_eligible_rows(ontology, entity_category, step_number)
    if not rows:
        raise ValueError(
            f"No ontology rows enabled for category {entity_category!r} "
            f"at step {step_number!r}"
        )
    sub_categories = tuple(dict.fromkeys(r.entity_sub_category for r in rows))
    selection_fp = selection_fingerprint(rows)

    document_id = document_ids.pop()
    passages = tuple(
        {
            "chunk_id": str(c.get("chunk_id") or ""),
            "chunk_text": c.get("chunk_text", ""),
        }
        for c in chunks
    )
    chunk_ids = tuple(p["chunk_id"] for p in passages)
    user_payload = {
        "document_id": document_id,
        "entity_category": entity_category,
        "types": compact_type_groups(rows),
        "passages": [dict(p) for p in passages],
    }

    provenance = build_provenance(
        prompt_id=prompt_id,
        prompt_fingerprint=provenance_base.prompt_fingerprint,
        project_context_fingerprint=provenance_base.project_context_fingerprint,
        locale_fingerprint=provenance_base.locale_fingerprint,
        model=provenance_base.model,
        reasoning_effort=provenance_base.reasoning_effort,
        ontology_fingerprint=selection_fp or provenance_base.ontology_fingerprint,
        predicate_fingerprint=provenance_base.predicate_fingerprint,
        input_table_version=provenance_base.input_table_version,
        memory_version=provenance_base.memory_version,
    )

    return StageARequest(
        prompt_id=prompt_id,
        entity_category=entity_category,
        processing_mode=mode,
        chunk_id=chunk_ids[0],
        document_id=document_id,
        user_payload=user_payload,
        provenance=provenance,
        allowed_sub_categories=sub_categories,
        step_number=step_number,
        selection_fingerprint=selection_fp,
        chunk_ids=chunk_ids,
        passages=passages,
    )


def build_stage_a_request(
    *,
    chunk: dict,
    entity_category: str,
    ontology: Ontology,
    project_profile: ProjectProfile,
    provenance_base: Provenance,
    step_number: Optional[int] = None,
) -> StageARequest:
    """Build a Stage A request for one chunk, as a pack of one.

    Takes one chunk dict and the same arguments as
    :func:`build_stage_a_pack_request`. The payload uses the ``passages``
    format with a single passage. Raises ``ValueError`` in the same cases.
    """
    return build_stage_a_pack_request(
        chunks=[chunk],
        entity_category=entity_category,
        ontology=ontology,
        project_profile=project_profile,
        provenance_base=provenance_base,
        step_number=step_number,
    )


@dataclass
class StageAPlan:
    """The Stage A call plan, printed before any inference.

    One call is one pack of adjacent chunks. ``source_chunks`` counts the
    chunks given to the plan. ``calls_by_category`` counts scheduled packs
    per category label. ``pack_size_distribution`` maps a pack size to how
    many packs have it. ``skipped_chunks`` lists chunks that get no request,
    with the reason. ``empty_categories`` lists (step, category) pairs with
    zero eligible rows. ``outside_coverage`` lists ontology rows marked True
    for a step whose category has no Stage A extractor.
    """

    source_chunks: int = 0
    pack_size: int = STAGE_A_PACK_SIZE
    chunks_by_step: dict[int, int] = field(default_factory=dict)
    calls_by_category: dict[str, int] = field(default_factory=dict)
    pack_size_distribution: dict[int, int] = field(default_factory=dict)
    rows_by_step_category: dict[tuple[int, str], int] = field(default_factory=dict)
    skipped_chunks: list[tuple[str, str]] = field(default_factory=list)
    empty_categories: list[tuple[int, str]] = field(default_factory=list)
    outside_coverage: dict[int, list[str]] = field(default_factory=dict)

    @property
    def total_calls(self) -> int:
        """Return the number of scheduled Stage A calls (packs)."""
        return sum(self.calls_by_category.values())

    @property
    def pack_count(self) -> int:
        """Return the number of packs. This equals ``total_calls``."""
        return self.total_calls

    def format(self) -> str:
        """Return the plan as readable text for a notebook cell."""
        lines = ["Stage A call plan"]
        lines.append(f"  source chunks: {self.source_chunks}")
        lines.append(f"  pack size (max chunks per call): {self.pack_size}")
        for step in sorted(self.chunks_by_step):
            lines.append(f"  step {step}: {self.chunks_by_step[step]} chunks")
        for label, n in self.calls_by_category.items():
            lines.append(f"  packed calls  {label}: {n}")
        lines.append(f"  total packs (scheduled calls): {self.pack_count}")
        if self.pack_size_distribution:
            dist = ", ".join(
                f"{n} of {size}"
                for size, n in sorted(self.pack_size_distribution.items(), reverse=True)
            )
            lines.append(f"  pack sizes: {dist}")
        for (step, label), n in sorted(self.rows_by_step_category.items()):
            lines.append(f"  eligible types, step {step}, {label}: {n}")
        for step, label in self.empty_categories:
            lines.append(f"  no calls: step {step}, {label} has zero enabled rows")
        for step, labels in sorted(self.outside_coverage.items()):
            if labels:
                lines.append(
                    f"  outside Stage A coverage at step {step}: {len(labels)} rows "
                    f"({', '.join(labels[:4])}{'...' if len(labels) > 4 else ''})"
                )
        if self.skipped_chunks:
            lines.append(f"  skipped chunks (no request): {len(self.skipped_chunks)}")
            for chunk_id, why in self.skipped_chunks[:5]:
                lines.append(f"    {chunk_id}: {why}")
        return "\n".join(lines)


@dataclass(frozen=True)
class _PackGroup:
    """One pack with the step and category it was built for."""

    step: int
    entity_category: str
    chunks: tuple[dict, ...]


def _plan_packs(
    chunks: Sequence[dict],
    ontology: Ontology,
    category_numbers: Sequence[str],
    pack_size: int,
) -> tuple[StageAPlan, list[_PackGroup]]:
    """Group chunks into packs and fill the plan. Shared by plan and build.

    Takes chunk dicts (each with ``chunk_id``, ``document_id``, and
    ``step_number``), the ontology, the category numbers, and the pack size.
    Builds packs per ``(document_id, step_number, entity_category)``. A
    chunk with a bad step gets no pack and a diagnostic. A category with zero
    eligible rows at a step gets no pack. Returns the plan and the packs.
    """
    if pack_size < 1:
        raise ValueError(f"pack_size must be at least 1, got {pack_size}")
    plan = StageAPlan(source_chunks=len(chunks), pack_size=pack_size)
    labels = categories_for_numbers(ontology, list(category_numbers))
    by_doc_step: dict[tuple[str, int], list[dict]] = {}
    for chunk in chunks:
        route = route_document(chunk.get("step_number"))
        if not route.ok:
            plan.skipped_chunks.append((str(chunk.get("chunk_id") or ""), route.diagnostic))
            continue
        step = int(route.step_number)
        plan.chunks_by_step[step] = plan.chunks_by_step.get(step, 0) + 1
        key = (str(chunk.get("document_id") or ""), step)
        by_doc_step.setdefault(key, []).append(chunk)

    packs: list[_PackGroup] = []
    distribution: Counter[int] = Counter()
    for (_document_id, step), group in by_doc_step.items():
        for label in labels:
            if not stage_a_supported(label):
                continue
            n_rows = len(stage_a_eligible_rows(ontology, label, step))
            plan.rows_by_step_category[(step, label)] = n_rows
            if n_rows == 0:
                if (step, label) not in plan.empty_categories:
                    plan.empty_categories.append((step, label))
                continue
            for pack in pack_chunks(group, pack_size):
                packs.append(_PackGroup(step, label, tuple(pack)))
                plan.calls_by_category[label] = plan.calls_by_category.get(label, 0) + 1
                distribution[len(pack)] += 1
    plan.pack_size_distribution = dict(distribution)
    for step in plan.chunks_by_step:
        plan.outside_coverage[step] = [
            f"{r.entity_category}/{r.entity}"
            for r in ontology.outside_coverage_rows(step)
        ]
    return plan, packs


def plan_stage_a(
    chunks: Sequence[dict],
    ontology: Ontology,
    category_numbers: Sequence[str],
    pack_size: int = STAGE_A_PACK_SIZE,
) -> StageAPlan:
    """Count the Stage A calls a run would make, without building prompts.

    Takes chunk dicts (each with ``chunk_id``, ``document_id``, and
    ``step_number``), the ontology, the selected category numbers, and the
    pack size. One call is one pack. A category with zero eligible rows at a
    step gets no call. A chunk with a bad step gets no call and a diagnostic.
    """
    plan, _packs = _plan_packs(chunks, ontology, category_numbers, pack_size)
    return plan


def build_stage_a_requests(
    chunks: Sequence[dict],
    *,
    ontology: Ontology,
    category_numbers: Sequence[str],
    project_profile: ProjectProfile,
    provenance_for: Callable[[str], Provenance],
    pack_size: int = STAGE_A_PACK_SIZE,
) -> tuple[list[StageARequest], StageAPlan]:
    """Build every Stage A request for a set of chunks.

    Takes chunk dicts with ``document_id`` and ``step_number``, the
    ontology, the selected category numbers, the project profile, a function
    that returns the provenance base for a prompt id, and the pack size.
    Packs never cross a document, a step, or a category. Skips chunks with an
    unusable step and categories with zero eligible rows. Returns one request
    per pack and the plan.
    """
    plan, packs = _plan_packs(chunks, ontology, category_numbers, pack_size)
    requests = [
        build_stage_a_pack_request(
            chunks=list(pack.chunks),
            entity_category=pack.entity_category,
            ontology=ontology,
            project_profile=project_profile,
            provenance_base=provenance_for(stage_a_prompt_id(pack.entity_category)),
            step_number=pack.step,
        )
        for pack in packs
    ]
    return requests, plan


NONE_OF_LISTED = "none_of_listed"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def validate_mentions(
    mentions: list[Mention],
    chunk_text: str,
    ontology: Ontology,
    *,
    reject_counts: Optional[MutableMapping[str, int]] = None,
    entity_category: Optional[str] = None,
    step_number: Optional[int] = None,
    enabled_rows: Optional[Sequence[OntologyRow]] = None,
) -> list[Mention]:
    """Filter mentions that pass span, type, and mode checks.

    Takes a mention list, chunk text, and ontology. Returns accepted
    mentions.

    Legacy mode (no ``entity_category``): each mention already carries a
    category and subcategory, and the pair must exist in the ontology.

    Compact mode (``entity_category`` given): the model returned only an
    ``ontology_entity`` type. This function fills the category, mode,
    subcategory, ``mention_kind`` and ``candidate_concept_id`` locally. The
    type must be one of ``enabled_rows``, or of the rows for ``step_number``
    when ``enabled_rows`` is not given. The model may answer
    ``none_of_listed``.

    Offsets: prefers model ``char_start`` and ``char_end`` when the text at
    that span matches ``surface_text`` after NFC and quote folding. Otherwise
    searches the chunk and rewrites offsets. Drops the mention when the
    surface is not found. Fixes ``mention_id`` when it does not match the
    deterministic id.

    When *reject_counts* is provided, increments reason keys such as
    ``bad_category``, ``excluded_mode``, ``mode_mismatch``, ``bad_pair``,
    ``none_of_listed``, ``disabled_type``, ``unknown_type``, and ``bad_span``.
    Recovered offsets increment ``span_recovered``.
    """
    counts: Counter[str] = Counter()
    accepted: list[Mention] = []
    compact = entity_category is not None
    if compact and enabled_rows is None:
        enabled_rows = stage_a_eligible_rows(ontology, entity_category, step_number)
    enabled_by_type: dict[str, list[OntologyRow]] = {}
    for r in enabled_rows or ():
        enabled_by_type.setdefault(r.entity, []).append(r)

    for m in mentions:
        if compact:
            try:
                mode = category_mode(entity_category)
            except ValueError:
                counts["bad_category"] += 1
                continue
            if mode in ("property", "excluded"):
                counts["excluded_mode"] += 1
                continue
            chosen = (m.ontology_entity or "").strip()
            if not chosen or chosen == NONE_OF_LISTED:
                counts["none_of_listed"] += 1
                continue
            candidates = enabled_by_type.get(chosen)
            if not candidates:
                if ontology.rows_for_type(entity_category, chosen):
                    counts["disabled_type"] += 1
                else:
                    counts["unknown_type"] += 1
                continue
            row = next(
                (c for c in candidates if c.entity_sub_category == m.entity_sub_category),
                candidates[0],
            )
            concept_id = m.candidate_concept_id
            if mode == "controlled":
                concept_id = concept_entity_id(entity_category, row.entity)
            m = replace(
                m,
                entity_category=entity_category,
                entity_sub_category=row.entity_sub_category,
                processing_mode=mode,
                ontology_entity=row.entity,
                mention_kind=m.mention_kind or _slug(row.entity_sub_category),
                candidate_concept_id=concept_id,
            )
        else:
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
