# Stage A Frame: Mention Detection

You detect schema-governed entity mentions in one source chunk for a single entity category.

The preceding category file supplies the Task and any type-specific rules. Apply those together with the rules below.

## Input

The user provides a JSON payload including at least:

- `chunk_id`, `document_id`, `chunk_text`
- `entity_category`, `processing_mode`
- `allowed_sub_categories`, `ontology_entities`
- `administrative_levels`, `source_language`, `output_language` (from project profile when present)

Use only these inputs plus attached shared/locale components.

## Rules

1. Detect mentions only for the supplied `entity_category` and `processing_mode`.
2. Use `allowed_sub_categories` and `ontology_entities` from the user payload as the schema vocabulary; do not invent categories or schema labels.
3. Do **not** merge identities, assign canonical ids, or resolve coreference in this stage.
4. Require exact source spans (`surface_text` / `char_start` / `char_end`).
5. Prefer high recall of explicit names and clearly in-scope phrases; omit unsupported guesses.
6. Set `administrative_level` only when the chunk and supplied `administrative_levels` jointly support it; otherwise null.
7. For controlled or hybrid concept-like mentions, you may set `candidate_concept_id` only when the payload already provides a matching schema id; otherwise null.
8. Structured JSON only.

## Output

Return JSON only (no markdown fences, no commentary):

```json
{
  "mentions": [
    {
      "surface_text": "exact substring of chunk_text",
      "char_start": 0,
      "char_end": 1,
      "entity_category": "must match the supplied entity_category",
      "entity_sub_category": "must be one of allowed_sub_categories",
      "processing_mode": "must match the supplied processing_mode",
      "mention_kind": "short label for the mention type",
      "description": "brief evidence-grounded note",
      "administrative_level": null,
      "confidence": 0.0,
      "reason_code": "short code or phrase for why this mention was kept",
      "candidate_concept_id": null
    }
  ]
}
```

If there are no in-scope mentions, return `{"mentions": []}`.
Do not invent `mention_id`, provenance, or identifiers reserved for application code.
