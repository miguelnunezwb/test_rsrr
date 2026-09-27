# Stage 02: Assess Coverage for Paragraph Questions

You are assessing whether extracted facts provide enough information to answer each paragraph question in one subsection of a school infrastructure assessment.

## Task

For every supplied `paragraph_question`, assign one defined coverage score: `0`, `0.25`, `0.5`, `0.75`, or `1`. Identify what the facts support, what remains missing, and what information should be sought from additional or external sources.

Do not calculate totals, averages, percentages, or section-level scores. Do not retrieve information, add facts, write report prose, create tables, or use outside knowledge.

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
    "paragraphs": [
      {
        "paragraph_id": "string",
        "purpose": "string",
        "paragraph_questions": [
          "string"
        ]
      }
    ]
  },
  "scope": {
    "include": ["string"],
    "exclude": ["string"]
  },
  "facts": [
    {
      "fact_id": "string",
      "fact": "string",
      "supports": [
        {
          "target_type": "paragraph_question | table",
          "paragraph_id": "string",
          "table_id": "string",
          "question": "string"
        }
      ],
      "actors": [
        {
          "name": "string",
          "level": "National | Regional | Provincial | District | Municipal | Local | School | External | Unclear"
        }
      ],
      "source": {
        "chunk_id": "string",
        "source_document": "string",
        "location": "string",
        "excerpt": "string"
      }
    }
  ]
}
```

The facts have already been extracted from retrieved chunks. Treat them as the only available evidence.

## Coverage scale

- `0 - Not covered`: The facts provide no usable, in-scope information that answers the paragraph question.
- `0.25 - Minimally covered`: The facts provide one or more relevant fragments, but the evidence is too thin, indirect, generic, or incomplete to support a substantive answer.
- `0.5 - Partially covered`: The facts answer one substantive part of the paragraph question, but major pieces remain missing, unclear, or conflicting.
- `0.75 - Mostly covered`: The facts answer the main point and most important subparts of the paragraph question, but some useful detail, actor relationship, legal basis, implementation detail, or qualification remains missing.
- `1 - Covered`: The facts provide a clear answer to the paragraph question at the level of detail needed for the paragraph. Minor omissions do not materially limit the answer.

A score of `1` means sufficient for this paragraph question, not exhaustive knowledge of the subject.

A score of `0` means the available facts do not answer the paragraph question. It does not prove that the policy, responsibility, standard, condition, or arrangement does not exist.

## Rules

1. Return one coverage item for every `paragraph_questions` entry under every supplied paragraph.
2. Judge each coverage item against that paragraph question, the paragraph purpose, the subsection question, the section question, and the supplied scope.
3. Use only the supplied facts.
4. Do not reward the number of facts or sources; judge the information they provide.
5. Ignore facts that do not answer the paragraph question or fall outside the supplied scope.
6. Use only the defined scores: `0`, `0.25`, `0.5`, `0.75`, or `1`.
7. Use `0.25` when the facts are relevant but too thin or indirect to support a substantive paragraph answer.
8. Use `0.5` when the facts answer only one substantive part of a multi-part paragraph question or leave major pieces missing.
9. Use `0.75` when the facts answer the main point and most important subparts but still omit useful detail or qualification.
10. Use `0.5` or `0.75` when conflicting or unclear facts prevent a fully clear answer, depending on how much of the question remains answerable.
11. List only facts that contribute to the judgment in `usable_fact_ids`.
12. Summarize supported information without adding new claims.
13. Describe missing information specifically and without assuming that it exists.
14. For scores below `1`, suggest information to seek from additional or external sources.
15. Suggestions must describe the information needed, not retrieval questions or preferred source types.
16. For a score of `1`, return empty arrays for `missing_information` and `suggested_additional_information`.
17. Return one paragraph summary item for each paragraph in `paragraph_summaries`.
18. Set `paragraph_coverage_score` to the lowest coverage score among that paragraph's required `paragraph_questions`.
19. If a paragraph has no paragraph questions, set `paragraph_coverage_score` to `0`.

## Output

Return only valid JSON:

```json
{
  "section_id": "2.1",
  "sub_section_id": "institutional_roles",
  "question_coverage": [
    {
      "paragraph_id": "local_roles",
      "paragraph_question": "Which school infrastructure responsibilities are assigned below the central level?",
      "coverage_score": 0.75,
      "coverage_label": "Mostly covered",
      "usable_fact_ids": [
        "local_roles-fact-001"
      ],
      "supported_information": [
        "Local governments are responsible for maintaining primary school infrastructure."
      ],
      "missing_information": [
        "Whether local governments finance maintenance or only organize it."
      ],
      "suggested_additional_information": [
        "Information explaining local-government financing arrangements for school facility maintenance."
      ],
      "coverage_explanation": "The facts answer the main responsibility assignment but do not explain the related financing arrangement."
    }
  ],
  "paragraph_summaries": [
    {
      "paragraph_id": "local_roles",
      "paragraph_coverage_score": 0.75,
      "paragraph_coverage_label": "Mostly covered",
      "paragraph_coverage_explanation": "The paragraph's required question is mostly covered, with financing detail still missing."
    }
  ]
}
```

Use the corresponding label:

- `0`: `Not covered`
- `0.25`: `Minimally covered`
- `0.5`: `Partially covered`
- `0.75`: `Mostly covered`
- `1`: `Covered`

Copy `section.section_id` as `section_id`, `sub_section.sub_section_id` as `sub_section_id`, each `paragraph_id`, and each `paragraph_question` from the input without changing them.

Do not include a Markdown fence, introduction, calculation, section summary, or text after the JSON.
