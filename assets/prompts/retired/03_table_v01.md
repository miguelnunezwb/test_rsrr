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
              "level": "National | Regional | Provincial | District | Municipal | Local | School | External | Unclear"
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

`fact` is a normalized English fact. `source_excerpt` is the direct source-language text supporting that fact. Use `source_excerpt` when a table column asks for direct quotes, truncated excerpts, or source-language text from a law, decree, regulation, policy, or other source. Use `source_document` and `source_location` when a table column asks for a source, decree, law, or reference.

`include_sub_sections` identifies the source sub-sections whose extracted facts were made eligible for the table. It is provenance for the evidence scope; do not render it as a column unless a configured column explicitly asks for it.

## Rules

1. Return one table object for every supplied `sub_section.tables` entry.
2. Use each table's `row_definition` to determine what one row represents.
3. A table item may produce zero, one, or several supported rows.
4. Preserve table order and keep rows from the same table item together.
5. Use each table's configured column labels, order, and content rules exactly.
6. Use only facts listed in that table item's `coverage.usable_fact_ids`.
7. Follow each table's `drafting_rules`.
8. When `coverage_score` is `0`, create one placeholder row using the item label in any predefined category column, if one exists, and the table's `missing_evidence_text` in every other cell.
9. For a score of `0.5` or `1`, use the table's `missing_evidence_text` in any cell for which the usable facts provide no information about the subject defined by that column's `content` rule for the row.
10. Preserve official names and actor names in the source language.
11. Keep cells concise and factual.
12. Combine facts only when they describe the same row subject under `row_definition`.
13. Do not combine distinct institutions, responsibilities, laws, policies, programs, standards, conditions, or other row subjects into one row.
14. Do not infer a row subject or cell value merely to complete the table.
15. When actors share one cell, label them as Lead or Supporting only when usable facts establish those roles.
16. If `require_source_excerpt` is true, use only facts with a nonempty `source_excerpt` for direct-quote or excerpt cells.
17. If `require_source_document` is true, use only facts with a nonempty `source_document` for source-reference cells.
18. If `require_citations` is true, cite each supported cell using the supplied `citation_id` in this format: `[^citation-001]`.
19. Do not create, alter, or invent citation IDs.
20. Supplied citation IDs use `citation-` followed by a three-digit, zero-padded number.
21. Do not include note definitions.
22. Return every citation ID used in each table once in that table's `used_citation_ids`.
23. Do not return citation IDs that do not appear in that table.
24. Use `<br>` to separate multiple entries within one cell when necessary.
25. Escape literal pipe characters inside cells so the Markdown table remains valid.
26. When a column requests a direct quote, quote only from `source_excerpt`; do not quote from the normalized English `fact`.
27. Truncate direct quotes only by preserving contiguous source text and using an ellipsis to mark omitted words.
28. Cite each direct quote or source reference with the applicable supplied `citation_id`.
29. Do not add headings, commentary, or coverage scores to the table Markdown.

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
