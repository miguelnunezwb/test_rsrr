# Stage A: Facility / Asset Mentions

## Task

Find facility and asset mentions for the supplied category: named sites, buildings, spaces, and utility or infrastructure subsystems in the text. Scope membership using `allowed_sub_categories` and `ontology_entities` from the payload.

Do not map mentions to canonical entities, rewrite the chunk, extract relationships, or use outside knowledge.

## Type-specific rules

1. Prefer specific named facilities when present; generic facility nouns are in scope only when the sentence treats them as a distinct asset reference.
