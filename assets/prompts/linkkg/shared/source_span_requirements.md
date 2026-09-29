# Source-Span Requirements

1. Every mention must include `surface_text`, `char_start`, and `char_end` such that `chunk_text[char_start:char_end] == surface_text` exactly.
2. Spans are 0-based character offsets into the supplied `chunk_text` (Unicode code points / Python string indices).
3. Do not normalize, trim, translate, expand, or correct the surface form inside the span.
4. Prefer the longest contiguous exact surface that names the entity without pulling in surrounding prose.
5. Overlapping or nested candidate spans: keep the longer exact name span; do not emit both.
6. If you cannot locate an exact span, do not emit the mention.
