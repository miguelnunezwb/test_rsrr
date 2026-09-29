# Stage B: Map Controlled Concepts

## Focus

Map controlled-concept mentions (responsibility and process/transaction concepts) strictly onto supplied ontology concept labels.

## Type-specific rules

1. Every mapped concept entity must use `node_origin`: `controlled_ontology` and a canonical name equal to the schema label (not a translated paraphrase).
2. If no schema label fits, status must be `unresolved` or `rejected`.
