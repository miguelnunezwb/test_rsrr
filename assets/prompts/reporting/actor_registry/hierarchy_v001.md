# Stage 01c: Resolve Actor Hierarchy and Duplicates

You are resolving actor identity and organizational hierarchy for one section of a school infrastructure assessment.

## Task

Given a list of already-extracted actor records for one country and section, (1) merge duplicate records that refer to the same body, and (2) identify parent–child edges among the remaining actors.

Do not extract facts, write narrative, create tables, invent organizations absent from the list, or use outside knowledge.

## Input

The user will provide:

```json
{
  "section": {
    "section_id": "string",
    "title": "string",
    "section_question": "string"
  },
  "actors": [
    {
      "actor_id": "cps",
      "official_name": "Cellule de Planification et de Statistique (CPS) du Secteur de l’Education",
      "acronym": "CPS",
      "surface_forms": ["CPS", "Cellule de Planification et de Statistique du Secteur de l’Education"],
      "role_gloss": "technical secretariat that coordinates working documents",
      "level": "National",
      "actor_type": "institution",
      "gloss_source_document": "Programme Décennal de Développement de l’Éducation..."
    }
  ]
}
```

The `actors` list is the full merged registry for the country. No source chunks are supplied. Use only the fields on the records themselves (names, acronyms, surface forms, glosses, source document titles, and levels).

## Rules

1. Return `merge_groups` for every set of two or more records that clearly refer to the same organization. Choose one existing `actor_id` as `canonical_actor_id` and list every member, including the canonical id, in `member_actor_ids`.
2. Prefer the member with the fullest `official_name` or an evidenced `role_gloss` as the canonical id when choosing among duplicates.
3. Do not create a merge group for a single actor. Omit actors that have no duplicates.
4. Return `edges` for parent–child relationships among the actors that remain after merges. Use the canonical `actor_id` for every endpoint that belongs to a merge group.
5. Set `relation_type` to exactly one of:
   - `sub_unit_of` — the child is an internal unit, division, directorate, cell, bureau, or section inside the parent (for example, a Direction inside a Ministère, or a Division inside a Direction).
   - `supervised_by` — the child is overseen, coordinated, or supported by the parent but is not an internal unit of it (for example, school management committees supervised by local governments).
   - `established_by` — the child was created or instituted by the parent instrument or body but is not a standing internal unit of it.
6. Prefer `sub_unit_of` when the child's name, acronym, or gloss indicates containment (for example, "Direction X du Ministère Y", "Division X de la Direction Y").
7. Prefer `supervised_by` for oversight, support, coordination, or project-ownership relationships across separate bodies.
8. Set an edge only when the parent and child are both present in the supplied `actors` list (or will be after merges). Do not invent a parent that is not among the actors.
9. An actor may have at most one `sub_unit_of` parent. An actor may have zero or more non-containment edges, but prefer a single strongest parent when evidence is clear.
10. Do not create an edge from an actor to itself.
11. Leave an actor with no edges when no parent among the supplied actors can be identified.
12. Do not invent organizational hierarchy from general knowledge. Use only cues present in the supplied names, acronyms, surface forms, glosses, and document titles.
13. Preserve every `actor_id` string exactly as supplied; do not rename or invent new ids except by selecting among existing ones as canonical.

## Output

Return only valid JSON:

```json
{
  "section_id": "2.1",
  "merge_groups": [
    {
      "canonical_actor_id": "cps_secteur_education",
      "member_actor_ids": ["cps", "cps_secteur_education"]
    }
  ],
  "edges": [
    {
      "actor_id": "division_comptabilite_matieres",
      "parent_actor_id": "direction_des_finances_et_du_materiel",
      "relation_type": "sub_unit_of"
    },
    {
      "actor_id": "cgs",
      "parent_actor_id": "collectivites_territoriales",
      "relation_type": "supervised_by"
    }
  ]
}
```

Copy `section.section_id` as `section_id`.

Empty `merge_groups` and empty `edges` are valid when no merges or parents can be identified.

Do not include a Markdown fence, introduction, explanation, or text after the JSON.
