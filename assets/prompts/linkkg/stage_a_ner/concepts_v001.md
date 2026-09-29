# Stage A: Controlled Concept Mentions (Responsibility and Process)

## Task

Find controlled-concept mentions for responsibility concepts and process/transaction concepts (schema categories whose processing mode is controlled). Map candidate phrases toward supplied ontology labels only; do not create free-form concept names.

Do not map mentions to canonical entities, rewrite the chunk, extract relationships, or use outside knowledge.

## Type-specific rules

1. `processing_mode` is `controlled`. Surface text remains the exact source span; schema alignment is expressed via `entity_sub_category` and optional `candidate_concept_id` when available.
2. If a phrase is only loosely related to a schema label, omit it or keep it with low confidence rather than forcing a label.
3. Do not extract named numbered laws, decrees, arrêtés, or similar titled instruments as responsibility or process concepts. Those spans belong to governing instruments (category 2), even when the text uses them in a governance context.
