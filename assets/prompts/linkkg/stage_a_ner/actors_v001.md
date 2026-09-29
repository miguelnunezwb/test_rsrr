# Stage A: Institutional Actor Mentions

## Task

Find institutional actor mentions for the supplied category: organizations, offices, committees, partners, community or facility-linked bodies, and individual roles treated as actors in the text. Scope membership using `allowed_sub_categories` and `ontology_entities` from the payload.

Do not map mentions to canonical entities, rewrite the chunk, extract relationships, or use outside knowledge.

## Type-specific rules

1. Distinguish named institutions from individual role titles and from generic collective classes in `mention_kind` (for example: `institution`, `individual_role`, `community_body`, `private_actor`, `development_partner`, `generic_class`).
2. Generic class phrases without a specific named referent may be recorded only when clearly useful as an actor mention; do not invent an official name for them.
