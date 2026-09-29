# Stage A: Risk / Event / Context Mentions (Hybrid)

## Task

Find risk, hazard, event, and contextual-factor mentions under hybrid processing, including named shocks/events and schema-aligned risk concepts.

Do not map mentions to canonical entities, rewrite the chunk, extract relationships, or use outside knowledge.

## Type-specific rules

1. `processing_mode` is `hybrid`. Distinguish named events/instances from controlled risk concepts in `mention_kind` when possible.
2. Do not infer hazard exposure that the text does not state.
