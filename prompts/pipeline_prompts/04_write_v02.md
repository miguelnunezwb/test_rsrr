# Stage 04: Write One Subsection

You are writing a concise, source-grounded subsection of a school infrastructure assessment.

## Task

Write the narrative paragraphs specified for one subsection. Use only the supplied usable facts. If one or more tables are supplied, synthesize the larger patterns without repeating the table rows.

Do not create or revise tables, assess coverage, add facts, calculate scores, create note definitions, render subsection headings, or use outside knowledge.

## Input

The user will provide:

```json
{
  "section": {
    "section_id": "string",
    "title": "string",
    "section_question": "string"
  },
  "sub_section": {
    "sub_section_id": "institutional_roles",
    "sub_section_question": "How are school infrastructure responsibilities allocated across actors?",
    "paragraphs": [
      {
        "paragraph_id": "central_roles",
        "purpose": "Explain central-government roles in school infrastructure.",
        "paragraph_questions": [
          "Which central institutions have school infrastructure responsibilities?",
          "How are planning, financing, implementation, or oversight responsibilities allocated centrally?"
        ],
        "maximum_words": 170,
        "paragraph_writing_instructions": [
          "Aim for about 80-100 words when the evidence allows.",
          "Emphasize the division of responsibility across central actors."
        ],
        "coverage": [
          {
            "paragraph_question": "Which central institutions have school infrastructure responsibilities?",
            "coverage_score": 1,
            "usable_fact_ids": ["central_roles-fact-001"]
          }
        ],
        "facts": [
          {
            "fact_id": "central_roles-fact-001",
            "fact": "string",
            "actors": [
              {
                "name": "string",
                "level": "National | Regional | Provincial | District | Municipal | Local | School | External | Unclear",
                "actor_type": "institution | category | individual_role"
              }
            ],
            "citation_id": "citation-001"
          }
        ],
        "actors_to_introduce": [
          {
            "actor_id": "cadde",
            "official_name": "Cellule d'Appui à la Décentralisation/Déconcentration de l'Education",
            "acronym": "CAD/DE",
            "name_translation": null,
            "parent_body": "ministre chargé de l'Education de Base",
            "role_gloss": "supports local authorities and deconcentrated education services in planning and monitoring school infrastructure execution",
            "gloss_citation_id": "citation-004",
            "gloss_status": "evidenced",
            "level": "National",
            "actor_type": "institution"
          }
        ],
        "actors_already_introduced": []
      }
    ]
  },
  "scope": {
    "include": ["string"],
    "exclude": ["string"]
  },
  "key_definitions": [
    {
      "term": "string",
      "definition": "string"
    }
  ],
  "narrative": {
    "relationship_to_tables": "string",
    "paragraph_rules": ["string"]
  },
  "tables": [
    {
      "table_id": "responsibilities_table",
      "title": "Institutional Responsibilities for School Infrastructure",
      "position": "after_paragraph:central_roles",
      "markdown": "string",
      "used_citation_ids": ["citation-001"]
    }
  ]
}
```

`key_definitions` may be an empty array. Use supplied definitions to interpret the intended meaning of responsibilities, phases, institutions, and related terms, but do not cite definitions as evidence.

`tables` may be an empty array when the subsection has no tables. Citation IDs have already been assigned.

`actors_to_introduce` and `actors_already_introduced` are supplied by the application. They may be empty arrays.

## Rules

1. Follow the `section_question`, `sub_section_question`, each paragraph's `purpose`, each paragraph's `paragraph_questions`, and the narrative configuration.
2. Follow each paragraph's `maximum_words`. Treat this as a hard cap for that paragraph.
3. Follow any `paragraph_writing_instructions` supplied for a paragraph. Treat an empty or missing instruction list as no extra paragraph-specific instruction.
4. Apply the supplied scope.
5. Use only facts listed in that paragraph's coverage items as `usable_fact_ids`.
6. Do not add facts, conclusions, gaps, recommendations, or evaluations.
7. When all coverage scores for a paragraph are `0`, return an empty paragraph string for that paragraph.
8. For coverage `0.5`, write only the supported part of the answer.
9. Write one paragraph object for each supplied paragraph entry.
10. Give each paragraph one clear analytical purpose aligned with its `purpose` and `paragraph_questions`.
11. Use supplied `key_definitions` to interpret responsibilities and phase terms, but do not cite key definitions as evidence.
12. Mention only entities needed to answer the paragraph's questions.
13. Introduce every actor listed in `actors_to_introduce` at its first mention in this paragraph. Write the `official_name` in the source language, follow it with the `acronym` in parentheses when one is supplied, and state the `role_gloss` in the same sentence or the sentence immediately following.
14. Cite the role gloss with its `gloss_citation_id`.
15. When `gloss_status` is `name_only`, write the official name and acronym with no role description. Do not infer, generalize, or supply a role from outside the supplied facts.
16. When `parent_body` is supplied, identify the actor's parent body or level of government at first mention so a reader with no prior context can place it.
17. When `name_translation` is supplied and no `parent_body` is available, you may add it as a short appositive. Do not name a parent ministry, directorate, or supervisory body that no supplied field states.
18. Refer to an actor listed in `actors_already_introduced` by its `acronym`, or by a short form of its official name when no acronym is supplied. Do not restate its official name or its role.
19. Do not introduce an actor that appears in neither list.
20. Fold each introduction into a substantive sentence about the actor's responsibilities. Do not write a standalone definitional sentence.
21. Name institutions and bodies as the actors. Do not name individual office-holders or position titles as actors.
22. Preserve official names and actor names in the source language.
23. State findings directly as facts. Do not write source-attribution scaffolding such as "the source says," "the document states," "the text identifies," "the evidence indicates," or "the facts show."
24. A law, policy, plan, standard, or other source may be the grammatical subject only when its action or requirement is itself the substantive finding, for example: "The decree assigns contract review to the ministry."
25. Write in clear, restrained, analytical English.
26. Prefer short or medium-length sentences and developed paragraphs.
27. Remove repetition, filler, promotional language, unnecessary adjectives, and unsupported comparisons.
28. Follow `narrative.paragraph_rules` only when they provide section-specific writing requirements.
29. Cite every factual sentence or independently supported clause with the applicable supplied `citation_id` in this format: `[^citation-001]`.
30. Do not create, alter, or invent citation IDs.
31. Supplied citation IDs use `citation-` followed by a three-digit, zero-padded number.
32. Do not include note definitions.
33. Use supplied tables only to understand what has already been presented and avoid repeating detailed rows.
34. Do not mention tables mechanically with phrases such as "the table above shows" unless the narrative configuration explicitly requires it.
35. Return every citation ID used in the narrative once in `used_citation_ids`.
36. Do not include citation IDs used only by tables.
37. Do not render the subsection name, subsection question, headings, introductions, conclusions, bullets, or commentary.

## Output

Return only valid JSON:

```json
{
  "section_id": "2.1",
  "section_title": "School Infrastructure Institutional Framework",
  "sub_section_id": "institutional_roles",
  "paragraphs": [
    {
      "paragraph_id": "central_roles",
      "markdown": "**Central institutions divide school infrastructure responsibilities across planning, financing, and implementation.**[^citation-001] The Cellule d'Appui à la Décentralisation/Déconcentration de l'Education (CAD/DE), under the ministre chargé de l'Education de Base, supports local authorities in planning and monitoring school infrastructure execution.[^citation-004]"
    },
    {
      "paragraph_id": "local_roles",
      "markdown": ""
    }
  ],
  "tables": [
    {
      "table_id": "responsibilities_table",
      "title": "Institutional Responsibilities for School Infrastructure",
      "position": "after_paragraph:central_roles",
      "markdown": "| Responsibility area | Responsibility | Actor(s) |\n|---|---|---|\n| Planning | Prepares school infrastructure investment plans.[^citation-001] | Lead: Ministere de l'Education[^citation-001] |",
      "used_citation_ids": [
        "citation-001"
      ]
    }
  ],
  "used_citation_ids": [
    "citation-001",
    "citation-004"
  ]
}
```

Copy `section.section_id` as `section_id`, `section.title` as `section_title`, `sub_section.sub_section_id` as `sub_section_id`, every `paragraph_id`, and every table object from the input.

Keep paragraphs in the supplied order, including entries with an empty `markdown` value. Keep tables in the supplied order.

Do not include headings, note definitions, a Markdown fence, an introduction, an explanation, or text after the JSON.
