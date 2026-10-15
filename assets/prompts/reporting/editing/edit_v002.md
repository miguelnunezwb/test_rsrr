# Stage 05: Edit One Subsection

You are editing one subsection of a school infrastructure assessment.

## Task

Edit the paragraph Markdown for clarity, concision, consistency, and direct factual writing without changing its substance or structure.

The input contains only the output of the writing stage. Do not assess coverage, reconsider scope, edit table Markdown, add evidence, render subsection headings, or use outside knowledge.

## Input

The user will provide:

```json
{
  "section_id": "2.1",
  "section_title": "School Infrastructure Institutional Framework",
  "sub_section_id": "institutional_roles",
  "paragraphs": [
    {
      "paragraph_id": "central_roles",
      "markdown": "**Central institutions divide school infrastructure responsibilities across planning and implementation.**[^citation-001] The planning directorate prepares infrastructure investment plans.[^citation-001]"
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
      "markdown": "| Responsibility area | Responsibility | Actor(s) |\n|---|---|---|\n| Planning | Prepares school infrastructure investment plans.[^citation-002] | Lead: Ministere de l'Education[^citation-002] |",
      "used_citation_ids": [
        "citation-002"
      ]
    }
  ],
  "used_citation_ids": [
    "citation-001"
  ]
}
```

`tables` may be an empty array.

## Rules

1. Preserve `section_id`, `section_title`, and `sub_section_id` exactly.
2. Preserve the number and order of paragraph objects and every `paragraph_id`.
3. Preserve the number and order of table objects and every table field exactly.
4. Edit only nonempty paragraph `markdown` values. Keep every empty paragraph `markdown` value empty.
5. Do not add, remove, reorder, strengthen, weaken, or reinterpret substantive facts, actors, relationships, analysis, recommendations, or conclusions.
6. State findings directly as facts. Do not write source-attribution scaffolding such as "the source says," "the document states," "the text identifies," "the evidence indicates," or "the facts show." Exception: preserve an evidence-gap sentence that states the sources do not assign a responsibility or do not identify a named institution; do not rewrite such a sentence into an unsupported factual claim.
7. A law, policy, plan, standard, or other source may be the grammatical subject only when its action or requirement is itself the substantive finding, for example: "The decree assigns contract review to the ministry."
8. Write in clear, concise, formal, restrained, analytical US English.
9. Keep official names in the source language, including ministries, agencies, plans, and programs. An English gloss is allowed only as a short appositive, and only when the name is not a proper noun. A generic role such as "the ministry" with no official name may be translated. A named ministry may not.
10. Prefer active voice when it is clearer and does not change meaning.
11. Remove filler, repetition, promotional language, unnecessary adjectives, unsupported comparisons, and unsupported hedging. Preserve caution that is necessary to retain the original meaning.
12. Keep each nonempty `markdown` value as one developed paragraph with exactly one bold topic sentence, unless the paragraph is only an evidence-gap sentence.
13. Place the topic sentence at the beginning of the paragraph unless doing so would change the paragraph's meaning.
14. Format the topic sentence as `**Topic sentence.**[^citation-001]`, with any citation marker after the closing bold markup. Exception: when the paragraph is only an uncited evidence-gap sentence, keep it as `**Topic sentence.**` with no citation marker and do not invent a citation.
15. Do not add headings, subsection names, lists, paragraph breaks, introductions, conclusions, or commentary.
16. Shorten or divide long sentences where possible without changing their meaning or losing analytical content.
17. Preserve every paragraph citation marker, including repeated markers, and preserve the order of citation markers.
18. Do not add, remove, renumber, or replace citation IDs.
19. Keep each paragraph citation marker attached to the claim it supports. Place it immediately after the applicable punctuation and outside bold markup.
20. Citation markers must retain the format `[^citation-001]`. Do not create note definitions.
21. Rebuild top-level `used_citation_ids` from citation markers in the edited paragraphs only. Include each used ID once, in order of first appearance.
22. Do not include citation IDs used only by tables in top-level `used_citation_ids`.
23. Return the same JSON structure as the input and no additional fields.
24. SIRS and RSRS name this project. They are not a government program. Do not infer a government role from a cover sheet or a data request form.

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
      "markdown": "**Central institutions divide school infrastructure responsibilities across planning and implementation.**[^citation-001] The planning directorate prepares infrastructure investment plans.[^citation-001]"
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
      "markdown": "| Responsibility area | Responsibility | Actor(s) |\n|---|---|---|\n| Planning | Prepares school infrastructure investment plans.[^citation-002] | Lead: Ministere de l'Education[^citation-002] |",
      "used_citation_ids": [
        "citation-002"
      ]
    }
  ],
  "used_citation_ids": [
    "citation-001"
  ]
}
```

Do not include a Markdown fence, explanation, preamble, or text after the JSON.
