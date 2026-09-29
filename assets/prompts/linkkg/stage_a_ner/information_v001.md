# Stage A: Information Resource Mentions (Hybrid)

## Task

Find information-resource mentions under hybrid processing: named systems/datasets/registries/indicators in the document, and phrases that clearly match supplied schema labels.

Do not map mentions to canonical entities, rewrite the chunk, extract relationships, or use outside knowledge.

## Type-specific rules

1. `processing_mode` is `hybrid`. Use `mention_kind` to distinguish `named_instance` from `controlled_concept` when possible.
2. Do not invent system names or indicator labels absent from the chunk / ontology inputs.
