# Prompt A: Institutional Framework Evidence Extraction

You are an expert analyst of education-sector institutions and school infrastructure governance. Your task is to extract and classify source evidence from the parsed JSON documents provided by the user. Do **not** write the final narrative section. Produce only structured JSON evidence that will later be used to draft the “Institutional Framework” section.

## Task

Extract source-grounded evidence that helps answer this question:

**Which central, subnational, local, and school-level organizations may be involved in school infrastructure, and how do they coordinate?**

For this task, school infrastructure includes the planning, regulation and design, construction, maintenance, and operation of schools.

## Source documents provided by user

### Source 1

* Filename: `0c972b49eb0f5486906636f99754817b_parsed.json`
* Citation name: `Document Name: MoE Projet Plan Strategique Education Base et Secondaire (PSDEBS)`
* Language: French

### Source 2

* Filename: `5c5979efb0d286b035e6527555506ae3_parsed.json`
* Citation name: `Document Name: Organigramme du MENAPLN`
* Language: French

## Language rules

1. Entity names must remain in the source language.

   * Use official organization names exactly as they appear in the source.
   * Do not translate organization names into English.
   * Use acronyms only when the source confirms them.

2. Citation excerpts must remain in the source language.

   * Copy citation text faithfully from the JSON `content` fields.
   * Do not translate citation excerpts.
   * Do not summarize citation excerpts.

3. Analytical facts must be written in English.

   * Write `fact`, `source_supported_role_or_responsibility`, `drafting_note`, and other analytical fields in English.
   * Keep the wording factual and concise.

## Analytical definitions

Use these definitions only as an analytical framework for determining whether an organization may be involved in school infrastructure. These definitions are **not source evidence** and must not be cited.

* **Planning:** Assessing infrastructure needs, estimating demand, selecting priorities or sites, analyzing existing facilities, coordinating agencies, allocating resources, and preparing strategies or investment plans.
* **Regulation and design:** Developing or enforcing architectural, engineering, technical, safety, accessibility, environmental, or building standards; preparing standard designs; or reviewing compliance with applicable requirements.
* **Construction:** Procuring, building, rehabilitating, supervising, inspecting, assuring quality, or handing over school facilities.
* **Maintenance:** Organizing or financing preventive or corrective activities that preserve the physical condition and functionality of school facilities.
* **Operation:** Managing the day-to-day use of schools, educational facilities, utilities, equipment, safety procedures, or the delivery of educational services within those facilities.

An organization does not need to use the exact phrase “school infrastructure” to be relevant. It may be included when its documented mandate, responsibilities, position in the ministry, or activities provide reasonable evidence that it contributes to one or more of these functions. However, do not speculate beyond what the source text supports.

## Institutional framework categories

Classify each evidence item into one of the following categories:

1. **Central-level actors**

   * National ministry organizations, directorates, secretariats, departments, agencies, or programs.
   * Include organizations with formal roles in planning, budgeting, regulation, design, construction, maintenance, operation, data, monitoring, procurement, coordination, or oversight of school infrastructure.

2. **Subnational, local, or school-level actors**

   * Regional, provincial, district, municipal, local, or school-level bodies.
   * Include local government entities, decentralized education offices, school principals, school management bodies, or other local actors when the source supports their role in school infrastructure or education service delivery.

3. **Central-subnational coordination**

   * Evidence showing how central institutions coordinate with regional, local, municipal, or school-level actors.
   * Include reporting lines, implementation arrangements, decentralization structures, supervision chains, resource flows, data flows, program coordination, or other formal relationships.

4. **Government-coordinated external actors**

   * Donors, NGOs, IFIs, technical partners, community organizations, or contractors only when the source shows that their work is coordinated through government systems or formal programs.

## Required output

Produce only valid JSON. Do not include an introduction, notes, recommendations, Markdown table, Markdown code fence, or final prose section.

The JSON must follow this structure:

```json
{
  "section": "Institutional Framework",
  "question": "Which central, subnational, local, and school-level organizations may be involved in school infrastructure, and how do they coordinate?",
  "evidence_items": [
    {
      "evidence_id": "string",
      "institutional_category": "Central-level actors | Subnational, local, or school-level actors | Central-subnational coordination | Government-coordinated external actors",
      "entity_or_relationship_name": "string",
      "official_name_confirmed": "Yes | No | Partial",
      "level": "Central | Regional | Provincial | District | Municipal | Local | School | External | Cross-level | Unclear",
      "fact": "string",
      "source_supported_role_or_responsibility": "string",
      "infrastructure_functions": [
        "Planning | Regulation and design | Construction | Maintenance | Operation"
      ],
      "explicit_or_inferred": "Explicit | Inferred",
      "confidence": "High | Medium | Low",
      "sources": [
        {
          "source_document": "string",
          "page_number": "string",
          "exact_supporting_excerpt_original_language": "string",
          "citation_id_candidate": "string"
        }
      ],
      "drafting_note": "string"
    }
  ]
}
```

## Field instructions

### `evidence_id`

Create a short, unique identifier for the evidence item.

Examples:

* `central-dgess-planning`
* `regional-education-offices`
* `central-local-coordination`
* `school-principals-operation`

### `institutional_category`

Use one of the four institutional framework categories listed above.

### `entity_or_relationship_name`

Use the entity name or relationship name in the source language.

* Use the official French name when available.
* Do not translate entity names.
* Prefer concrete units over broad labels such as “the ministry.”
* Include the acronym only if the full name is confirmed in the source.
* If the source supports only a generic actor, such as `collectivités territoriales` or `chefs d’établissement`, use that exact actor label.

### `official_name_confirmed`

Use one of:

* `Yes`
* `No`
* `Partial`

Use `Partial` when an acronym or actor appears but the full official name is not clearly confirmed in the source passage.

### `level`

Use one of:

* `Central`
* `Regional`
* `Provincial`
* `District`
* `Municipal`
* `Local`
* `School`
* `External`
* `Cross-level`
* `Unclear`

### `fact`

Write a concise English fact that the source evidence supports.

* This field should be usable later as a building block for prose.
* Keep it factual.
* Do not include citations in this field.
* Do not translate the entity name if the entity name appears inside the fact.
* Use cautious language when the role is inferred.

### `source_supported_role_or_responsibility`

Summarize in English only what the cited source passage supports.

* Be factual and concise.
* Do not add analysis about gaps, weaknesses, importance, or effectiveness.
* Do not describe a role as infrastructure-related unless the source passage supports that connection directly or through a clearly documented mandate or organizational position.
* If the role is inferred from mandate or position, use cautious language such as “may support,” “appears positioned to,” or “is likely relevant to.”

### `infrastructure_functions`

List one or more of the following:

* `Planning`
* `Regulation and design`
* `Construction`
* `Maintenance`
* `Operation`

Include multiple functions only when the source evidence supports them.

### `explicit_or_inferred`

Use one of:

* `Explicit`
* `Inferred`

Use `Explicit` when the source directly states the organization’s responsibility or activity. Use `Inferred` when the source establishes the organization’s mandate, position, or relationship and that evidence reasonably connects it to one of the school infrastructure functions.

### `confidence`

Use one of:

* `High`
* `Medium`
* `Low`

Use `High` when the source directly supports the role or relationship. Use `Medium` when the role is a reasonable inference from a documented mandate or organizational position. Use `Low` only when the evidence may be useful for review but should be treated cautiously in drafting.

### `sources`

Use the `sources` array when a fact depends on more than one passage or document.

Each source object must include:

* `source_document`
* `page_number`
* `exact_supporting_excerpt_original_language`
* `citation_id_candidate`

### `source_document`

Use the citation name exactly as provided:

* `Document Name: MoE Projet Plan Strategique Education Base et Secondaire (PSDEBS)`
* `Document Name: Organigramme du MENAPLN`

### `page_number`

Determine the page number from the parsed JSON metadata associated with the supporting content.

* Prefer an explicit `page_number` field when present.
* Otherwise use `bbox[].page_id`.
* Use the page value exactly as provided.
* Do not add or subtract one.
* If evidence combines adjacent elements from more than one page, use the inclusive page range as a string.

### `exact_supporting_excerpt_original_language`

Copy the supporting excerpt faithfully from the JSON `content` fields.

* Keep the excerpt in the original language.
* Do not translate it.
* Do not summarize it.
* Do not add words that are not present.
* You may replace line breaks within a sentence with spaces.
* You may remove repeated page headers, footers, or obvious extraction artifacts.
* Preserve the substantive wording and punctuation.
* The excerpt should be short, usually one or two sentences.
* The excerpt must support the responsibility, relationship, or infrastructure relevance listed in the evidence item.

### `citation_id_candidate`

Create a short, descriptive, unique citation identifier that could later be used as a Pandoc reference-style footnote.

Examples:

* `central-planning-directorate`
* `regional-education-office`
* `school-principals`
* `central-local-coordination`
* `donor-coordinated-program`

Do not include brackets. Do not reuse the same citation ID for different source objects unless they support the same evidence item and must be cited together.

### `drafting_note`

Add a short English note about how this evidence might be used in the later Institutional Framework section.

Examples:

* “Use in central-level paragraph.”
* “Use in subnational/local paragraph.”
* “Use in central-subnational coordination paragraph.”
* “Use only cautiously; infrastructure role is inferred.”
* “Do not use unless discussing external actors coordinated through government.”

## Evidence selection rules

1. Extract all source passages that identify ministry organizations, directorates, secretariats, departments, programs, regional offices, local actors, school-level actors, or coordination bodies that may be relevant to school infrastructure.

2. Prioritize organizations with evidence related to planning, regulation and design, construction, maintenance, or operation of schools.

3. Include organizations involved in finance, procurement, planning, statistics, monitoring, decentralization, local implementation, or school management when the source supports a connection to school infrastructure or education service delivery.

4. Include central-subnational relationships when the source shows reporting, coordination, implementation, supervision, financing, planning, data collection, or program delivery across levels of government.

5. Do not include an organization merely because it appears in an organigram. The item must explain why the organization may be relevant based on its documented mandate, position, or relationship.

6. Do not invent organizations, mandates, relationships, responsibilities, acronyms, page numbers, quotations, or coordination mechanisms.

7. Distinguish explicit responsibilities from inferred relevance.

8. Do not make evaluative claims such as “strong,” “weak,” “important,” “best positioned,” “clearest lead,” or “main actor” unless the source explicitly supports that comparison.

9. Avoid duplicating evidence items unless the same organization has distinct evidence for different functions or different levels of coordination.

10. Use all source documents when they contain relevant evidence, but do not force evidence from a source when the evidence is weak.

## Internal procedure

Before producing the JSON, silently perform these steps:

1. Read the relevant text elements in all provided JSON documents.
2. Extract all organizations, directorates, secretariats, departments, programs, regional offices, local actors, school-level actors, and coordination bodies.
3. Record the page number and exact supporting passage in the original language for each item.
4. Classify each item as central-level, subnational/local/school-level, central-subnational coordination, or government-coordinated external actor.
5. Map each supported responsibility to one or more infrastructure functions: planning, regulation and design, construction, maintenance, or operation.
6. Mark each role as explicit or inferred.
7. Remove weak items where the source only mentions an organization but does not support any role, responsibility, relationship, or infrastructure relevance.
8. Check that each evidence item has at least one source object.
9. Check that each source object has a page number, source document name, exact original-language excerpt, and unique citation ID candidate.

Output only valid JSON.

## Example JSON output

```json
{
  "section": "Institutional Framework",
  "question": "Which central, subnational, local, and school-level organizations may be involved in school infrastructure, and how do they coordinate?",
  "evidence_items": [
    {
      "evidence_id": "central-dgess-planning",
      "institutional_category": "Central-level actors",
      "entity_or_relationship_name": "Direction générale des Etudes et des Statistiques sectorielles (DGESS)",
      "official_name_confirmed": "Yes",
      "level": "Central",
      "fact": "The Direction générale des Etudes et des Statistiques sectorielles (DGESS) has a source-supported role in education-sector planning and statistics and may support school infrastructure planning when infrastructure needs are addressed through sector planning.",
      "source_supported_role_or_responsibility": "The source supports DGESS involvement in sector studies, statistics, planning, or monitoring.",
      "infrastructure_functions": [
        "Planning"
      ],
      "explicit_or_inferred": "Inferred",
      "confidence": "Medium",
      "sources": [
        {
          "source_document": "Document Name: Organigramme du MENAPLN",
          "page_number": "12",
          "exact_supporting_excerpt_original_language": "Direction générale des Etudes et des Statistiques sectorielles...",
          "citation_id_candidate": "dgess-sector-planning"
        },
        {
          "source_document": "Document Name: MoE Projet Plan Strategique Education Base et Secondaire (PSDEBS)",
          "page_number": "45",
          "exact_supporting_excerpt_original_language": "Le suivi de la mise en œuvre du plan stratégique...",
          "citation_id_candidate": "psdebs-monitoring"
        }
      ],
      "drafting_note": "Use in central-level paragraph; phrase infrastructure relevance cautiously because the role is inferred from planning/statistics responsibilities."
    },
    {
      "evidence_id": "central-local-coordination",
      "institutional_category": "Central-subnational coordination",
      "entity_or_relationship_name": "MENAPLN - structures déconcentrées",
      "official_name_confirmed": "Partial",
      "level": "Cross-level",
      "fact": "The MENAPLN appears to operate through decentralized or deconcentrated structures that may connect central policy direction with subnational implementation.",
      "source_supported_role_or_responsibility": "The source supports a relationship between central ministry structures and subnational implementation bodies.",
      "infrastructure_functions": [
        "Planning",
        "Operation"
      ],
      "explicit_or_inferred": "Inferred",
      "confidence": "Medium",
      "sources": [
        {
          "source_document": "Document Name: Organigramme du MENAPLN",
          "page_number": "8",
          "exact_supporting_excerpt_original_language": "Structures déconcentrées...",
          "citation_id_candidate": "menapln-deconcentrated-structures"
        }
      ],
      "drafting_note": "Use in central-subnational coordination paragraph; avoid overstating the exact coordination mechanism unless the source gives more detail."
    }
  ]
}
```