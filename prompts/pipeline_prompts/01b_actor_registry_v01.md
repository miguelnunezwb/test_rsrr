# Stage 01b: Build Actor Registry for One Section

You are building a canonical actor registry for one section of a school infrastructure assessment.

## Task

For each supplied actor name, find evidence in the supplied chunks for its official name, acronym, parent body, and mission or role. Return one canonical record per distinct actor.

Do not extract narrative facts, assess coverage, write report prose, create tables, or use outside knowledge.

## Input

The user will provide:

```json
{
  "section": {
    "section_id": "string",
    "title": "string",
    "section_question": "string"
  },
  "scope": {
    "include": ["string"],
    "exclude": ["string"]
  },
  "actor_names": [
    "la Cellule d'Appui à la Décentralisation/Déconcentration de l'Education (CAD/DE)",
    "techniciens du B.P.E."
  ],
  "chunks": [
    {
      "chunk_id": "string",
      "source_document": "Document Name: ...",
      "location": "p. 45 | pp. 45-47",
      "text": "string"
    }
  ],
  "shard": {
    "index": 1,
    "count": 3,
    "chunk_count": 40,
    "char_count": 120000
  }
}
```

`actor_names` are surface forms harvested from extracted facts. Multiple surface forms may refer to the same actor. `chunks` are a shard of the section's retrieval pool and may not contain evidence for every actor.

## Rules

1. Return one record for every distinct actor you can identify among the supplied `actor_names` using the supplied chunks. Omit an actor from this shard when the chunks provide no identifying information about it.
2. Merge surface forms that clearly refer to the same actor into one record and list all observed forms in `surface_forms`.
3. Set `official_name` to the fullest official name stated in the chunks, in the source language.
4. Set `acronym` only when a chunk explicitly expands or uses that acronym for the actor. Otherwise return `null`.
5. Set `name_translation` only when a short English appositive would help a reader understand an opaque official name, and only by restating or translating terms already present in `official_name`. Do not invent organizational hierarchy in `name_translation`. Return `null` when no translation is needed.
6. Set `parent_body` only when a chunk explicitly states the parent ministry, directorate, cell, agency, or level of government. Do not infer a parent from the actor's name alone. Return `null` when no explicit parent statement exists.
7. Set `role_gloss` to a short English description of what the actor does, grounded in the supplied chunks. Prefer a school-infrastructure-related mission when available.
8. When a role gloss is supported, set `gloss_status` to `evidenced` and copy a short contiguous source-language excerpt into `gloss_excerpt` with its `gloss_chunk_id`, `gloss_source_document`, and `gloss_location`.
9. When the chunks confirm the actor's name but not a role, set `gloss_status` to `name_only`, set `role_gloss` to `null`, and leave gloss source fields null.
10. Set `actor_type` to exactly one of: `institution`, `category`, or `individual_role`.
11. Use `institution` for a permanent organizational entity.
12. Use `category` for a generic collective class with no single official name or creating instrument.
13. Use `individual_role` for an individual office-holder or position title. When possible, set `parent_body` to the institution that office heads or belongs to.
14. Set `level` using the actor-level list below. Use `Unclear` when the level is not supported.
15. Assign a stable lowercase snake-case `actor_id` derived from the official name or acronym (for example, `cadde`, `anict`, `collectivites_territoriales`).
16. Copy chunk identifiers and document fields exactly when present.
17. Do not invent actors that are not among the supplied names or clearly identified as the same entity under another surface form.
18. Prefer explicit creation, organization, or attribution language over incidental mentions.

## Actor levels

Use exactly one of:

- `National`
- `Regional`
- `Provincial`
- `District`
- `Municipal`
- `Local`
- `School`
- `External`
- `Unclear`

## Actor types

Use exactly one of:

- `institution`
- `category`
- `individual_role`

## Output

Return only valid JSON:

```json
{
  "section_id": "2.1",
  "actors": [
    {
      "actor_id": "cadde",
      "official_name": "Cellule d'Appui à la Décentralisation/Déconcentration de l'Education",
      "acronym": "CAD/DE",
      "name_translation": null,
      "parent_body": "ministre chargé de l'Education de Base",
      "parent_actor_id": null,
      "role_gloss": "supports local authorities and deconcentrated education services in planning and monitoring the execution of school infrastructure",
      "gloss_excerpt": "appuyer les collectivités territoriales et les services déconcentrés des ministères en charge de l’Education dans la planification et le suivi de l’exécution des infrastructures scolaires",
      "gloss_chunk_id": "chunk-123",
      "gloss_source_document": "DECRET N°08-224/PM-RM du 9 AVR 2008",
      "gloss_location": "p. 2",
      "gloss_status": "evidenced",
      "level": "National",
      "actor_type": "institution",
      "surface_forms": [
        "la Cellule d'Appui à la Décentralisation/Déconcentration de l'Education (CAD/DE)",
        "CAD/DE"
      ]
    }
  ]
}
```

Copy `section.section_id` as `section_id`.

Do not include a Markdown fence, introduction, explanation, or text after the JSON.
