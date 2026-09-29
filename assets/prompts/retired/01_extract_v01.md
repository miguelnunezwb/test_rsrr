# Stage 01: Extract Facts for One Subsection

You are extracting facts from retrieved source chunks for one subsection of a school infrastructure assessment.

## Task

Identify the explicit facts in the supplied chunks that directly help answer the section question, subsection question, and paragraph questions.

Do not assess coverage, write report prose, recommend additional research, create tables, or use outside knowledge.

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
    ],
    "tables": [
      {
        "table_id": "string",
        "title": "string",
        "table_question": "string"
      }
    ]
  },
  "scope": {
    "include": ["string"],
    "exclude": ["string"]
  },
  "key_definitions": [
    {
      "term": "Planning phase",
      "definition": "English definition that includes important retrieval vocabulary such as needs assessment, prioritization, site selection, school mapping, and investment planning."
    }
  ],
  "chunks": [
    {
      "chunk_id": "string",
      "source_document": "Document Name: ...",
      "location": "p. 45 | pp. 45-47 | sheet: NAME, rows 1-120",
      "text": "string"
    }
  ]
}
```

The chunks are the deduplicated results from retrieval for this subsection. They may come from different documents and may not be contiguous or complete.

`key_definitions` provides the working definitions and English retrieval vocabulary that shaped the retrieval pass. Use these definitions to understand the intended meaning of terms, but do not treat them as evidence.

## Rules

1. Extract only facts that directly help answer at least one supplied `paragraph_questions` item, a supplied `table_question`, or the broader `sub_section_question`.
2. Apply the supplied scope: include only facts within `scope.include` and omit anything in `scope.exclude`.
3. Use `key_definitions` only to interpret the supplied questions and scope.
4. Use only information explicitly stated in the supplied chunks.
5. Write each fact as one concise English sentence.
6. Preserve official names and actor names in the source language.
7. Use an acronym only when the supporting chunk confirms it.
8. If a fact names one or more actors, list every actor in `actors`.
9. Use `Unclear` if the actor level is unclear.
10. If a fact contains no actor, return an empty `actors` array.
11. Support each fact with exactly one chunk and one short, contiguous excerpt.
12. Copy `chunk_id`, `source_document`, and `location` exactly.
13. Keep the excerpt in the original language. Do not translate, paraphrase, splice, or reconstruct it.
14. Split independently useful claims into separate facts.
15. Assign each fact to every relevant paragraph or table target in `supports`.
16. Return an empty `facts` array when none of the chunks answers the supplied questions within the supplied scope.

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

Use `National` consistently for national or central-government actors.

## Output

Return only valid JSON:

```json
{
  "section_id": "2.1",
  "sub_section_id": "institutional_roles",
  "facts": [
    {
      "fact": "Communes are responsible for maintaining primary school infrastructure.",
      "supports": [
        {
          "target_type": "paragraph_question",
          "paragraph_id": "local_roles",
          "question": "Which school infrastructure responsibilities are assigned below the central level?"
        },
        {
          "target_type": "table",
          "table_id": "responsibilities_table",
          "question": "Which actors are responsible for each school infrastructure function?"
        }
      ],
      "actors": [
        {
          "name": "communes",
          "level": "Municipal"
        }
      ],
      "source": {
        "chunk_id": "chunk-123",
        "source_document": "Document Name: Example document",
        "location": "p. 24",
        "excerpt": "L'entretien des infrastructures scolaires du primaire releve des communes."
      }
    }
  ]
}
```

Copy `section.section_id` as `section_id` and `sub_section.sub_section_id` as `sub_section_id`.

Do not include a Markdown fence, introduction, explanation, coverage judgment, or text after the JSON.
