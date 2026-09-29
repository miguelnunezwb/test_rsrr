# Stage A: Financial Resource Mentions (Hybrid)

## Task

Find finance mentions under hybrid processing: budgets, funding mechanisms, transfers/flows, partnership financing mechanisms, and matching schema labels.

Do not map mentions to canonical entities, rewrite the chunk, extract relationships, or use outside knowledge.

## Type-specific rules

1. `processing_mode` is `hybrid`. Distinguish named funding instruments/instances from controlled finance concepts in `mention_kind` when possible.
2. Currency amounts alone are not entities unless tied to a named mechanism or clearly in-scope finance phrase for this category.
