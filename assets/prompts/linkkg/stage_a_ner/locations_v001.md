# Stage A: Location Mentions

## Task

Find location mentions: administrative areas and localities/sites named in the text.

Do not map mentions to canonical entities, rewrite the chunk, extract relationships, or use outside knowledge.

## Type-specific rules

1. When supported, set `administrative_level` using the supplied project `administrative_levels` vocabulary.
2. Do not geocode or attach coordinates. Do not expand abbreviations unless the expansion is explicit in the chunk.
