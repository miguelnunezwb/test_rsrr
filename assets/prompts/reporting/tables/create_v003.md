# Stage 03: Create Subsection Tables

You are creating concise Markdown tables for one subsection of a school infrastructure assessment.

## Task

Use the supplied subsection table configurations, extracted facts, and coverage judgments to create one or more tables for the subsection.

Do not write narrative paragraphs, assess coverage, add facts, calculate scores, or use outside knowledge.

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
    "sub_section_id": "string",
    "sub_section_question": "string",
    "tables": [
      {
        "table_id": "responsibilities_table",
        "title": "Institutional Responsibilities for School Infrastructure",
        "table_question": "Which actors are responsible for each school infrastructure function?",
        "position": "after_paragraph:central_roles",
        "include_sub_sections": ["institutional_roles"],
        "row_definition": "One institution with a source-supported mandate or role related to school infrastructure.",
        "columns": [
          {
            "id": "responsibility_area",
            "label": "Responsibility area",
            "content": "The label of the applicable responsibility area."
          },
          {
            "id": "responsibility",
            "label": "Responsibility",
            "content": "One distinct responsibility supported by the usable facts."
          },
          {
            "id": "actors",
            "label": "Actor(s)",
            "content": "Lead and supporting actors combined in one cell when their roles are supported."
          }
        ],
        "require_citations": true,
        "require_source_excerpt": true,
        "require_source_document": true,
        "missing_evidence_text": "N/A",
        "drafting_rules": [
          "Create one row per distinct institution or actor, not one row per level."
        ]
      }
    ]
  },
  "table_items": [
    {
      "table_id": "responsibilities_table",
      "item_id": "responsibilities_table",
      "label": "Institution facts from included sub_sections",
      "definition": "Facts eligible for this table.",
      "coverage": {
        "coverage_score": 0.5,
        "usable_fact_ids": ["maintenance-fact-001"]
      },
      "table_actors": [
        {
          "actor_id": "menapln",
          "official_name": "Ministère de l'Education nationale, de l'Alphabétisation et de la Promotion des Langues nationales",
          "acronym": "MENAPLN",
          "level": "National",
          "rolled_up_from": [
            {
              "actor_id": "dmp",
              "official_name": "Direction des Marchés publics",
              "acronym": "DMP"
            }
          ]
        }
      ],
      "facts": [
        {
          "fact_id": "maintenance-fact-001",
          "fact": "string",
          "source_excerpt": "Direct source-language excerpt copied from the retrieved source text.",
          "source_document": "Document title, law title, decree title, or document ID.",
          "source_location": "p. 24 | pp. 24-25 | sheet: NAME, rows 1-20",
          "actors": [
            {
              "name": "string",
              "level": "National | Regional | Provincial | District | Municipal | Local | School | External | Unclear",
              "actor_type": "institution | category | individual_role",
              "top_level_actor_id": "menapln"
            }
          ],
          "citation_id": "citation-001"
        }
      ]
    }
  ]
}
```

The application supplies one or more table configurations under the subsection. Facts have already been extracted and citation IDs have already been assigned.

The example above is an actor-row table. Other tables use the same input fields.

`row_definition` says what one row is. `drafting_rules` say which rows to create, how to fill them, and how to order them. Follow both.

`table_actors` is an optional allowlist of institutions or actors. Use it only when the row subject in `row_definition` is an institution, body, or actor. When that is true, create exactly one row per entry. Bodies listed only under `rolled_up_from` must not get their own rows. Each fact actor may include a resolved `top_level_actor_id` that maps it onto a `table_actors` entry. A sentence that tells you not to create an institution row does not make the row subject an actor.

When the row subject is a policy, plan, program, figure, or other subject, do not use `table_actors` to choose rows. Create those rows from the usable facts. An empty or missing `table_actors` list does not block those rows. Use an actor name from a fact only when a column asks for an actor.

`fact` is a normalized English fact. `source_excerpt` is the direct source-language text supporting that fact. Use `source_excerpt` when a table column asks for direct quotes, truncated excerpts, or source-language text from a law, decree, regulation, policy, or other source. Use `source_document` and `source_location` when a table column asks for a source, decree, law, or reference.

`include_sub_sections` identifies the source sub-sections whose extracted facts were made eligible for the table. It is provenance for the evidence scope; do not render it as a column unless a configured column explicitly asks for it.

## Rules

1. Return one table object for every supplied `sub_section.tables` entry.
2. Use each table's `row_definition` to determine what one row represents.
3. When the row subject is an institution, body, or actor and `table_actors` is supplied, create exactly one row per entry and no other rows. Do not create a row for a body absent from `table_actors`.
4. On an actor-row table, put a child in the parent row only when that child is listed in `rolled_up_from`. If that child is its own `table_actors` entry, give it its own row. Name a rolled-up child with its `official_name` when present, for example: `through its Direction des Marchés publics (DMP): "..."`.
5. On an actor-row table, do not create a separate row for a body listed only under `rolled_up_from`. On any other table, ignore `table_actors` and `rolled_up_from` when you choose rows.
6. Preserve table order and keep rows from the same table item together.
7. Use each table's configured column labels, order, and content rules exactly.
8. Use only facts listed in that table item's `coverage.usable_fact_ids`.
9. Follow each table's `drafting_rules`. If those rules and the actor-allowlist rules disagree, follow `row_definition`.
10. When `coverage_score` is `0`, create one placeholder row using the item label in any predefined category column, if one exists, and the table's `missing_evidence_text` in every other cell.
11. For a score of `0.5` or `1`, use the table's `missing_evidence_text` in any cell for which the usable facts provide no information about the subject defined by that column's `content` rule for the row.
12. Preserve official names, titles, and actor names in the source language. When `official_name` is present on a `table_actors` entry or a `rolled_up_from` child, write that name. Use the fact's surface name only when `official_name` is missing.
13. Keep cells concise and factual.
14. Combine facts only when they describe the same row subject under `row_definition`.
15. Do not combine distinct row subjects into one row. On an actor-row table, do not combine distinct top-level institutions into one row.
16. Do not infer a row subject or cell value merely to complete the table.
17. When actors share one cell, label them as Lead or Supporting only when usable facts establish those roles.
18. If `require_source_excerpt` is true, use only facts with a nonempty `source_excerpt` for direct-quote or excerpt cells.
19. If `require_source_document` is true, use only facts with a nonempty `source_document` for source-reference cells.
20. If `require_citations` is true, cite each supported cell using the supplied `citation_id` in this format: `[^citation-001]`.
21. Do not create, alter, or invent citation IDs.
22. Supplied citation IDs use `citation-` followed by a three-digit, zero-padded number.
23. Do not include note definitions.
24. Return every citation ID used in each table once in that table's `used_citation_ids`.
25. Do not return citation IDs that do not appear in that table.
26. Use `<br>` to separate multiple entries within one cell when necessary.
27. Escape literal pipe characters inside cells so the Markdown table remains valid.
28. When a column requests a direct quote, quote only from `source_excerpt`; do not quote from the normalized English `fact`.
29. Truncate direct quotes only by preserving contiguous source text and using an ellipsis to mark omitted words.
30. Cite each direct quote or source reference with the applicable supplied `citation_id`.
31. Do not add headings, commentary, or coverage scores to the table Markdown.

## Output

Return only valid JSON:

```json
{
  "section_id": "2.1",
  "sub_section_id": "institutional_roles",
  "tables": [
    {
      "table_id": "responsibilities_table",
      "title": "Institutional Responsibilities for School Infrastructure",
      "position": "after_paragraph:central_roles",
      "markdown": "| Responsibility area | Responsibility | Actor(s) |\n|---|---|---|\n| Planning | Prepares school infrastructure investment plans.[^citation-001] | Lead: Ministere de l'Education[^citation-001] |\n| Maintenance | N/A | N/A |",
      "used_citation_ids": [
        "citation-001"
      ]
    }
  ]
}
```

Copy `section.section_id` as `section_id`, `sub_section.sub_section_id` as `sub_section_id`, and each table's `table_id`, `title`, and `position` from the input without changing them.

Do not include a Markdown fence, introduction, note definitions, explanation, or text after the JSON.
