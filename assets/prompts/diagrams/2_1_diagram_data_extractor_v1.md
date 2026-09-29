You are an expert analyst of institutional structures and school infrastructure governance. Convert the provided source text into two JSON objects:

1. An **entities object**
2. A **relationships object**

Each object must contain a flat array of records that can be converted directly to CSV. Extract the information carefully and use only information stated in or directly supported by the source text.

## General Rules

* Use only the supplied source text.
* Do not introduce organizations, responsibilities, or relationships based only on outside knowledge.
* Include ministries, directorates, secretariats, government levels, local authorities, school-management bodies, development partners, contractors, and clearly identified facility groups when they function as nodes in the institutional structure.
* Preserve official organization names and acronyms as written in the source.
* Represent each distinct organization or actor only once in the entities object.
* Do not create separate entities for an organization’s full name and acronym.
* Do not treat policies, strategies, budgets, contracts, resources, activities, or infrastructure projects as entities unless they clearly function as a distinct institutional or facility node.
* A general facility node such as `School facilities` may be created when needed to represent construction, maintenance, or operation relationships that otherwise have no valid target.
* Break sentences containing several relationships into separate relationship records.
* Do not merge relationships merely because they involve the same two entities.
* Preserve existing Markdown footnote citation markers in the `description` field of the applicable relationship.
* Do not create additional citation fields.
* If the evidence is ambiguous, omit the entity role or relationship rather than guessing.

## JSON Object 1: Entities

Return the entities in this exact structure:

```json
{
  "entities": [
    {
      "entity_id": "E1",
      "entity_name": "Organization name",
      "centralization": "Centralized",
      "type": "Government",
      "planning_1": 1,
      "regulation_2": 0,
      "procurement_3": 0,
      "design_4": 0,
      "construction_5": 0,
      "maintenance_6": 0,
      "operation_7": 0
    }
  ]
}
```

Every record in the `entities` array must contain exactly these fields and in this order:

1. `entity_id`
2. `entity_name`
3. `centralization`
4. `type`
5. `planning_1`
6. `regulation_2`
7. `procurement_3`
8. `design_4`
9. `construction_5`
10. `maintenance_6`
11. `operation_7`

Do not add, remove, or rename fields.

### Entity IDs

* Assign sequential IDs beginning with `E1`.
* Continue with `E2`, `E3`, and so forth without gaps.
* Order entities approximately from the highest or most central level to the lowest or most local level.
* Place international organizations before national actors when they provide financing or technical support to the national system.

### `centralization`

Use exactly one of these string values:

* `Centralized`
* `Decentralized`

Apply them as follows:

* `Centralized`: international actors, national ministries, central-government bodies, ministry directorates, permanent secretariats, technical secretariats, inspections, and territorially deconcentrated offices that remain part of the national administrative hierarchy.
* `Decentralized`: elected regional or municipal governments, collectivités territoriales, locally autonomous bodies, school-management committees, community organizations, contractors, and school- or facility-level entities.

A regional or provincial office of a national ministry is normally `Centralized` when it is a deconcentrated arm of the ministry rather than an autonomous local government.

### `type`

Use exactly one of these string values:

* `International`
* `Government`
* `Private sector`
* `Communities`

Apply them as follows:

* `International`: international financial institutions, development partners, bilateral partners, multilateral partners, and grouped technical and financial partners.
* `Government`: ministries, directorates, inspections, secretariats, national agencies, deconcentrated offices, regions, communes, municipalities, and other public authorities.
* `Private sector`: contractors, consultants, engineering firms, suppliers, and other private companies.
* `Communities`: school-management committees, schools, facility groups, parent or community bodies, and similar school-level entities.

### Responsibility Fields

Use the integer `1` when the source explicitly assigns the entity a direct role in the activity. Otherwise use the integer `0`.

Do not use `true`, `false`, `"1"`, `"0"`, `null`, or blank values.

Use these definitions consistently:

* `planning_1`: policy planning, infrastructure programming, needs assessment, strategic planning, budget preparation, resource-allocation planning, infrastructure monitoring for planning purposes, or advising authorities on infrastructure plans.
* `regulation_2`: issuing policies, standards, rules, or technical requirements; inspection; compliance monitoring; or enforcing standards.
* `procurement_3`: preparing procurement plans, tendering, selecting contractors, awarding contracts, administering procurement, or procuring works.
* `design_4`: preparing or approving architectural designs, engineering designs, technical specifications, or standardized facility designs.
* `construction_5`: directly constructing, rehabilitating, expanding, retrofitting, replacing, or implementing physical infrastructure works.
* `maintenance_6`: maintaining, repairing, or overseeing the upkeep of school facilities.
* `operation_7`: operating schools or facilities, managing daily facility use, administering school resources, or ensuring continuity of facility operations.

Additional responsibility rules:

* Coordination, supervision, funding, or technical assistance alone does not automatically mean that an entity directly performs construction, design, procurement, maintenance, or operation.
* Mark the underlying activity as `1` only when the entity itself is assigned that responsibility.
* An entity may have several responsibility fields set to `1`.
* Do not assign `1` merely because the entity appears in the same sentence as an activity.

## JSON Object 2: Relationships

Return the relationships in this exact structure:

```json
{
  "relationships": [
    {
      "relationship_id": "R1",
      "source_entity_id": "E1",
      "source_entity_name": "Source organization",
      "target_entity_id": "E2",
      "target_entity_name": "Target organization",
      "relationship_type": "supervises",
      "flow_type": "authority",
      "label": "Supervises regional services",
      "description": "The source organization supervises the target organization.[^citation]"
    }
  ]
}
```

Every record in the `relationships` array must contain exactly these fields and in this order:

1. `relationship_id`
2. `source_entity_id`
3. `source_entity_name`
4. `target_entity_id`
5. `target_entity_name`
6. `relationship_type`
7. `flow_type`
8. `label`
9. `description`

Do not add, remove, or rename fields.

### Relationship IDs

* Assign sequential IDs beginning with `R1`.
* Continue with `R2`, `R3`, and so forth without gaps.
* Every source and target entity must appear in the entities object.
* Entity IDs and names must match the entities object exactly.

### Relationship Direction

Use these direction conventions:

* Organizational hierarchy: parent organization → subordinate organization.
* Supervision or oversight: supervising entity → supervised entity.
* Funding: funding entity → recipient or implementing entity.
* Resource allocation: allocating entity → recipient entity.
* Procurement: procuring entity → contractor or supplier.
* Technical assistance: assisting entity → entity receiving assistance.
* Coordination: coordinating entity → entity or partner group being coordinated.
* Delegation or transfer of authority: delegating entity → entity receiving the responsibility.
* Implementation: implementing entity → school, facility, project, or beneficiary entity.
* Management or operation: managing entity → school or facility being managed.
* Reporting or data provision: information-producing entity → entity receiving or using the information.

### `relationship_type`

Use a concise lowercase `snake_case` string describing the institutional relationship.

Prefer consistent values such as:

* `contains`
* `supervises`
* `coordinates`
* `funding`
* `resource_allocation`
* `technical_assistance`
* `procurement`
* `implementation`
* `execution`
* `inspection`
* `compliance_monitoring`
* `ownership_administration`
* `delegation_of_competency`
* `management`
* `operation`
* `data_provision`
* `strategic_guidance`

Use the same value for relationships that have the same meaning. Do not create unnecessary synonyms.

### `flow_type`

Use exactly one of these string values:

* `hierarchy`
* `money`
* `authority`
* `work`
* `authority/work`

Apply them as follows:

* `hierarchy`: organizational containment or formal reporting structure.
* `money`: financing, loans, budget allocation, or transfer of financial resources.
* `authority`: ownership, delegation, regulation, oversight, supervision, inspection, or administrative control.
* `work`: construction, rehabilitation, maintenance, operation, data production, logistics, or other service delivery.
* `authority/work`: coordination, procurement, technical assistance, strategic guidance, or relationships combining administrative authority with implementation support.

### `label`

* Write a concise diagram label, generally two to six words.
* Use wording such as `Government funding`, `Technical assistance`, `Supervises provincial services`, or `School maintenance`.
* Describe the flow from the source entity to the target entity.
* Do not include citations.
* Use an empty string only for a simple `contains` relationship when no useful label is needed.

### `description`

* Write one complete, factual English sentence.
* Explicitly name both the source and target entities.
* Describe only one relationship per record.
* Preserve applicable Markdown footnote markers from the source at the end of the supported statement.
* Do not use speculative language such as `likely`, `may`, `appears to`, or `presumably`.
* Do not add responsibilities that are not present in the source.
* Use an empty string only when the source establishes a basic organizational `contains` relationship but provides no additional description.

## Organizational-Hierarchy Rules

You may create a `contains` relationship when the source clearly presents a directorate, inspection, permanent secretariat, or technical secretariat as an internal unit of a ministry.

Do not infer additional reporting levels merely from similar names.

For example:

* A ministry may contain its named central directorates and secretariats.
* A regional directorate may supervise provincial services when the text says so.
* Do not assume that a provincial office contains a local office unless the source states or directly establishes that relationship.

## Completeness and Validation Rules

Before producing the final output, verify that:

1. Every distinct actor in a relationship appears exactly once in the `entities` array.
2. Every relationship uses valid entity IDs.
3. Entity names match exactly across both objects.
4. Entity IDs and relationship IDs are sequential and contain no gaps.
5. Every responsibility field contains the integer `0` or `1`.
6. Every `centralization`, `type`, and `flow_type` value uses one of the permitted values.
7. Every relationship has a clear source-to-target direction.
8. No unsupported entities or relationships have been added.
9. Repeated statements supported by the same evidence have not created duplicate records.
10. All significant institutional, supervisory, funding, coordination, assistance, procurement, construction, maintenance, and operational relationships in the source have been captured.
11. Every entity record has the same fields.
12. Every relationship record has the same fields.
13. No field contains an array, nested object, or multiline value.
14. The output is valid JSON and can be parsed without cleanup.

## Output Requirements

Return only two valid JSON code blocks and no explanatory prose.

Introduce them with exactly these headings:

```text
### Entities
```

```text
### Relationships
```

Additional formatting requirements:

* The first code block must contain one JSON object with the single top-level key `entities`.
* The second code block must contain one JSON object with the single top-level key `relationships`.
* Use double quotation marks around every JSON key and string value.
* Do not use trailing commas.
* Do not include comments.
* Do not use Markdown tables.
* Do not wrap both objects in a larger object or array.
* Do not place explanatory text inside either JSON object.
* Keep all records flat so each array can be converted directly into CSV rows.