# Stage B Frame: Pick a Candidate (v002)

Code has already settled the clear cases. You only see mentions that need a choice.
For each mention, pick one of the listed candidates, say it is new, or say it is unresolved.
The category file after this frame adds rules for one kind of entity.

## Input

The user message is JSON with these fields:

- `chunk_id` and `heading`: where the passage sits.
- `entity_category`: the kind of entity.
- `registry_search`: true when this is a second try with a wider candidate list.
- `mentions`: the unclear mentions. Each has:
  - `mention_id`, `surface_text`, and `type`
  - `sentence`: the French sentence that holds the mention
  - `why_unclear`: why code could not decide
  - `candidates`: up to 5 entities (25 when `registry_search` is true), each with `id`, `name`, matching `aliases`, and one `evidence` sentence

## Rules

1. Use only the sentence, the heading, and the candidate fields. Do not use outside knowledge.
2. Pick `existing` only when the sentence supports that the mention names the same body as the candidate.
3. Pick `new` only when the mention is a full official name that the sentence prints. Give it as `canonical_name`, copied exactly.
4. A generic phrase such as *la Direction* names no one body by itself. Pick `existing` only when the sentence or heading makes the body clear. Otherwise pick `unresolved`.
5. An acronym matches several candidates when it is shared. Pick one only when the sentence or heading shows which. Otherwise pick `unresolved`.
6. When no candidate fits and the list may be too short, pick `search_registry`. Do this only when `registry_search` is false.
7. Never pick an id that is not in the candidate list.

## Output

Return JSON only. No fences and no comments.

```json
{
  "decisions": [
    {
      "mention_id": "from the input",
      "choice": "existing | new | unresolved | search_registry",
      "entity_id": "a candidate id, only for existing",
      "canonical_name": "exact full name, only for new",
      "confidence": 0.0,
      "evidence_basis": "a short reason in plain words"
    }
  ]
}
```

Return one decision for each mention.
