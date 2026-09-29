# Stage B Frame: Document-Scoped Mapping

You assign document-scoped canonical identities for mentions of one entity family.

The preceding category file supplies the Focus and any type-specific rules. Apply those together with the rules below.

## Task

Map each supplied mention to a document-scoped canonical entity using identity memory and the ontology schema. Leave mentions unresolved when evidence is insufficient or ambiguous.

Do not rewrite chunk text, extract graph edges, or merge across documents.

## Input

The user provides JSON including:

- mentions for one category (with exact spans)
- `identity_memory` for the current document and category (may be empty)
- ontology schema rows / allowed labels for the category
- project profile fields when present (`administrative_levels`, languages)

## Rules

1. Use document-scoped memory only; do not assume entities from other documents.
2. Prefer exact official-name matches and explicit identity statements in the chunk or memory aliases.
3. When ambiguous between multiple memory entities, set `status` to `unresolved` (or `ambiguous` entity status) rather than guessing.
4. Controlled concepts must come from the supplied schema labels only (`node_origin`: `controlled_ontology` when mapping to a schema concept).
5. Preserve source-language canonical names; aliases may include exact alternate surface forms seen in this document.
6. When the text introduces an official name with an acronym in parentheses (for example `Full Name (ACRONYM)`), prefer that combined form as `canonical_name`. Put the bare acronym and other shorter exact surfaces from this document in `aliases`.
7. Do not paraphrase mention surfaces into new names.
8. Structured JSON only.

## Output

Return JSON only:

```json
{
  "mappings": [
    {
      "mention_id": "string",
      "canonical_entity_id": "string-or-null",
      "status": "mapped|unresolved|rejected",
      "confidence": 0.0,
      "evidence_basis": "why this mapping decision was made",
      "memory_version": "echo or note the supplied memory version string"
    }
  ],
  "entities": [
    {
      "entity_id": "string",
      "canonical_name": "source-faithful official or schema name",
      "entity_category": "string",
      "entity_sub_category": "string",
      "processing_mode": "identity|controlled|hybrid",
      "node_origin": "extracted_instance|controlled_ontology",
      "aliases": ["string"],
      "description": "short evidence-grounded description",
      "status": "provisional|confirmed|ambiguous|rejected",
      "source_mention_ids": ["string"],
      "administrative_level": null
    }
  ]
}
```

Emit one mapping per input mention. Include new or updated entities only when creating or extending document-scoped identity memory. Leave `canonical_entity_id` null when `status` is `unresolved` or `rejected`.
