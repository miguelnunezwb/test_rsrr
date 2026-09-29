"""Stage C text resolution and fidelity checks.

Applies replacement ledgers to chunk text and verifies resolved output.
Builds :class:`ResolvedChunk` records for graph extraction.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Iterable, Optional

from rsrs.linkkg.records import (
    MentionMapping,
    Provenance,
    Replacement,
    ResolvedChunk,
)


def apply_replacement_ledger(
    original_text: str,
    ledger: list[Replacement],
) -> str:
    """Apply replacement ledger entries to chunk text.

    Takes original text and a replacement list. Returns the resolved text.

    Applies edits from the end of the text toward the start. Only ledger
    spans change. Replacements must not overlap. Each span must match
    ``original_surface`` in the source text.
    """
    if not ledger:
        return original_text

    ordered = sorted(ledger, key=lambda r: (r.original_start, r.original_end))
    for i in range(1, len(ordered)):
        prev, cur = ordered[i - 1], ordered[i]
        if cur.original_start < prev.original_end:
            raise ValueError(
                f"Overlapping replacements at {prev.original_start}-"
                f"{prev.original_end} and {cur.original_start}-{cur.original_end}"
            )

    text = original_text
    for rep in sorted(ledger, key=lambda r: r.original_start, reverse=True):
        if rep.original_start < 0 or rep.original_end > len(original_text):
            raise ValueError(
                f"Replacement span out of bounds: {rep.original_start}-"
                f"{rep.original_end} for text length {len(original_text)}"
            )
        if rep.original_start > rep.original_end:
            raise ValueError(
                f"Invalid replacement span: {rep.original_start}-{rep.original_end}"
            )
        span = original_text[rep.original_start : rep.original_end]
        if span != rep.original_surface:
            raise ValueError(
                f"Replacement surface mismatch at {rep.original_start}: "
                f"expected {rep.original_surface!r}, found {span!r}"
            )
        # Apply from end to start so earlier offsets stay valid.
        text = (
            text[: rep.original_start]
            + rep.replacement_text
            + text[rep.original_end :]
        )
    return text


def check_fidelity(
    original_text: str,
    resolved_text: str,
    ledger: list[Replacement],
    mappings: list[MentionMapping],
) -> tuple[bool, str | None]:
    """Check that resolved text matches a valid ledger application.

    Takes original text, resolved text, a ledger, and Stage B mappings.
    Returns ``(True, None)`` on success or ``(False, reason)`` on failure.

    Every ledger entry must have a mapped Stage B entity. Ledger application
    must succeed with valid bounds, surfaces, and no overlap. Resolved text
    must equal that application byte for byte outside approved spans.
    Concept phrases must keep source wording. An English schema gloss in
    ``replacement_text`` fails the check.
    """
    mapped_entity_ids = {
        m.canonical_entity_id
        for m in mappings
        if m.status == "mapped" and m.canonical_entity_id
    }
    for rep in ledger:
        if rep.canonical_entity_id not in mapped_entity_ids:
            return (
                False,
                f"replacement lacks mapped Stage B entity: "
                f"{rep.canonical_entity_id}",
            )
        concept_reason = _concept_translation_reason(rep)
        if concept_reason is not None:
            return False, concept_reason

    try:
        rebuilt = apply_replacement_ledger(original_text, list(ledger))
    except ValueError as exc:
        return False, str(exc)

    if rebuilt != resolved_text:
        # Any mismatch outside ledger spans fails fidelity.
        return False, "resolved_text does not match ledger application"

    return True, None


def build_resolved_chunk(
    *,
    chunk_id: str,
    original_text: str,
    ledger: list[Replacement] | tuple[Replacement, ...],
    mappings: list[MentionMapping],
    unresolved_mention_ids: Iterable[str],
    provenance: Provenance,
    resolved_version: str,
    resolved_text: Optional[str] = None,
) -> ResolvedChunk:
    """Build a :class:`ResolvedChunk` from a ledger and run fidelity checks.

    Takes chunk id, original text, ledger, mappings, unresolved mention ids,
    provenance, and resolved version. Optional resolved text overrides the
    ledger application. Returns a :class:`ResolvedChunk`.

    When *resolved_text* is omitted, this function applies the ledger to
    *original_text*. On fidelity failure it stores *original_text* so graph
    extraction can still read the source chunk.
    """
    ledger_list = list(ledger)
    try:
        derived = apply_replacement_ledger(original_text, ledger_list)
    except ValueError as exc:
        return ResolvedChunk(
            chunk_id=chunk_id,
            resolved_version=resolved_version,
            resolved_text=original_text,
            ledger=tuple(ledger_list),
            unresolved_mention_ids=tuple(unresolved_mention_ids),
            fidelity_ok=False,
            provenance=provenance,
            rejection_reason=str(exc),
        )

    candidate = derived if resolved_text is None else resolved_text
    ok, reason = check_fidelity(
        original_text, candidate, ledger_list, mappings
    )
    return ResolvedChunk(
        chunk_id=chunk_id,
        resolved_version=resolved_version,
        resolved_text=candidate if ok else original_text,
        ledger=tuple(ledger_list),
        unresolved_mention_ids=tuple(unresolved_mention_ids),
        fidelity_ok=ok,
        provenance=provenance,
        rejection_reason=None if ok else reason,
    )


# Internal helpers for concept translation detection.

_ASCII_WORD = re.compile(r"[A-Za-z]+")


def _strip_diacritics(text: str) -> str:
    """Remove combining accent marks from text for token comparison."""
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _alpha_tokens(text: str) -> set[str]:
    """Extract lowercase ASCII word tokens from text."""
    return {m.group(0).casefold() for m in _ASCII_WORD.finditer(_strip_diacritics(text))}


def _looks_like_schema_label(name: str) -> bool:
    """Return True when a name looks like an English schema concept label."""
    if not name or any(ord(ch) > 127 for ch in name):
        return False
    words = [w for w in re.split(r"[\s/.-]+", name) if w]
    if not (1 <= len(words) <= 4):
        return False
    return all(w[:1].isupper() and w.isascii() and w.replace("'", "").isalpha() for w in words)


def _concept_translation_reason(rep: Replacement) -> str | None:
    """Return a rejection reason when a concept phrase was translated.

    Takes one :class:`Replacement`. Returns a reason string or ``None``.

    Concept ledger rows should keep ``replacement_text`` equal to
    ``original_surface``. Identity replacements may expand to a canonical
    name in the same language. Those are not flagged here.
    """
    if rep.replacement_text == rep.original_surface:
        return None
    if rep.replacement_text != rep.canonical_name:
        return None
    if rep.original_surface.casefold() == rep.canonical_name.casefold():
        return None
    if not _looks_like_schema_label(rep.canonical_name):
        return None

    orig_tokens = _alpha_tokens(rep.original_surface)
    repl_tokens = _alpha_tokens(rep.replacement_text)
    # Same-language expansion shares at least one content word.
    if orig_tokens and repl_tokens and orig_tokens & repl_tokens:
        return None
    # Short all-caps acronyms may expand to a longer official name.
    surface = rep.original_surface.strip()
    if (
        1 <= len(surface) <= 6
        and surface.isupper()
        and surface.isalpha()
        and len(rep.replacement_text) > len(surface)
    ):
        return None

    return (
        "concept phrase translated in replacement_text: "
        f"{rep.original_surface!r} -> {rep.replacement_text!r}"
    )
