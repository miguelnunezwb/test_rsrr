# Stage B: Map Institutional Actors

## Focus

Map institutional actor mentions to document-scoped actor entities.

## Type-specific rules

1. Individual roles map to role entities unless the text explicitly identifies the parent institution as the referent of that span.
2. Do not invent hierarchy edges here; only identity mapping.
3. When an institution is introduced as `Full Name (ACRONYM)` in the chunk, keep that combined form as `canonical_name` and list the acronym among `aliases`.
