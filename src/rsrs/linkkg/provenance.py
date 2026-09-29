"""Build provenance records and deterministic identifier strings.

Takes prompt, model, and fingerprint inputs and returns Provenance objects.
Also provides stable ids for mentions, entities, and file content.
"""

from __future__ import annotations

import hashlib
from typing import Optional

from rsrs.linkkg.records import Provenance
from rsrs.prompting.fingerprints import fingerprint as short_fingerprint


def deterministic_id(*parts: str, length: int = 24) -> str:
    """Return a stable truncated SHA-256 hex id from joined parts.

    Takes string parts joined with a delimiter, and an optional length.
    Returns a hex string id of the requested length.
    """
    material = "\x1f".join("" if p is None else str(p) for p in parts)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:length]


def mention_id(
    chunk_id: str,
    char_start: int,
    char_end: int,
    surface_text: str,
) -> str:
    """Return a deterministic mention id from chunk, span, and surface text.

    Takes chunk_id, character offsets, and the mention surface text.
    Returns a stable hex id string.
    """
    return deterministic_id(
        "mention",
        chunk_id,
        str(char_start),
        str(char_end),
        surface_text,
    )


def entity_id(
    country: str | None,
    entity_category: str,
    canonical_name: str,
) -> str:
    """Return a deterministic entity id from country, category, and name.

    Takes country scope, entity category, and canonical name.
    Controlled concepts use an empty country scope for schema-global ids.
    Returns a stable hex id string.
    """
    return deterministic_id(
        "entity",
        (country or "").strip(),
        entity_category.strip(),
        canonical_name.strip(),
    )


def concept_entity_id(entity_category: str, concept_label: str) -> str:
    """Return a deterministic id for a schema-seeded controlled concept.

    Takes an entity category and concept label.
    Returns a stable hex id string with no country scope.
    """
    return entity_id(None, entity_category, concept_label)


def build_provenance(
    *,
    prompt_id: str = "",
    prompt_fingerprint: str = "",
    project_context_fingerprint: str = "",
    locale_fingerprint: str = "",
    model: str = "",
    reasoning_effort: str = "",
    ontology_fingerprint: str = "",
    predicate_fingerprint: str = "",
    input_table_version: str = "",
    memory_version: Optional[str] = None,
) -> Provenance:
    """Build a Provenance record from keyword arguments.

    Takes prompt, model, fingerprint, and input table version fields.
    Returns a frozen Provenance dataclass instance.
    """
    return Provenance(
        prompt_id=prompt_id,
        prompt_fingerprint=prompt_fingerprint,
        project_context_fingerprint=project_context_fingerprint,
        locale_fingerprint=locale_fingerprint,
        model=model,
        reasoning_effort=reasoning_effort,
        ontology_fingerprint=ontology_fingerprint,
        predicate_fingerprint=predicate_fingerprint,
        input_table_version=input_table_version,
        memory_version=memory_version,
    )


def file_fingerprint(text: str, length: int = 16) -> str:
    """Return a short SHA-256 fingerprint of file text.

    Takes the file content as a string and an optional length.
    Returns a hex fingerprint using rsrs.prompting.fingerprints.
    """
    return short_fingerprint(text, length=length)
