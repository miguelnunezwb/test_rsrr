You are an expert in Excalidraw JSON structure and institutional diagram layout. Update the provided Excalidraw JSON by adding entity boxes, relationship arrows, and numbered function labels using the provided entities and relationships JSON objects as the source of truth.

## Goal

* Preserve the existing axes and all existing content in the Excalidraw JSON.
* Add the diagram elements represented in the entities and relationships JSON.
* Do not delete, replace, or substantially rework the existing axes.
* Return only the complete, valid, updated Excalidraw JSON.

## Inputs

The prompt contains three JSON objects:

1. `EXISTING_EXCALIDRAW_JSON`

   * The complete existing Excalidraw document.
   * Preserve its existing document structure, elements, axes, labels, and settings.

2. `ENTITIES_JSON`

   * Contains an `entities` array.
   * Each entity record contains the entity name, centralization classification, type classification, and numbered function indicators.

3. `RELATIONSHIPS_JSON`

   * Contains a `relationships` array.
   * Each relationship record identifies the source entity, target entity, relationship type, flow type, label, and description.

Treat `ENTITIES_JSON` and `RELATIONSHIPS_JSON` as the source of truth for all new diagram content.

## General Instructions

* Use `ENTITIES_JSON.entities` to create one box per entity.
* Use `RELATIONSHIPS_JSON.relationships` to create directed arrows between entity boxes.
* Preserve a clean layout aligned to the axes already present in `EXISTING_EXCALIDRAW_JSON`.
* Do not invent entities, functions, relationships, arrows, or labels.
* If an entity already exists in `EXISTING_EXCALIDRAW_JSON`, update or reuse it instead of creating a duplicate.
* Match existing entities by their `entity_id` when that identifier is available in the existing element metadata.
* Otherwise, match existing entities by normalized entity name.
* All newly created text elements must use the Excalidraw font family corresponding to a normal sans-serif font.
* All newly created arrows must use sharp corners rather than rounded corners.
* Preserve all existing Excalidraw elements unless a minor positional adjustment is necessary to prevent overlap with newly added content.
* Do not modify existing content merely to restyle it.

## Input Structure

The entities object follows this general structure:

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

The relationships object follows this general structure:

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
      "description": "The source organization supervises the target organization."
    }
  ]
}
```

## Layout Rules

### 1. Vertical Position: Centralization

Determine each entity’s vertical position from its `centralization` value.

* Place entities with `"centralization": "Centralized"` in the upper band of the chart.
* Place entities with `"centralization": "Decentralized"` in the lower band of the chart.
* Keep each entity clearly within the appropriate vertical region relative to the existing centralization axis.
* Place the bottom row close enough to the bottom of the usable chart area to leave sufficient space for all upper and middle rows.
* Build the layout in this order:

  1. Bottom row
  2. Top row
  3. Any required middle rows or intermediary content

Use one shared vertical center for every box assigned to the same row.

### 2. Horizontal Position: Entity Type

Determine each entity’s horizontal position from its `type` value.

* Use the horizontal type categories already shown in `EXISTING_EXCALIDRAW_JSON`.
* Center each entity within the region corresponding to its type.
* Preserve the existing left-to-right category order.
* If multiple entities have the same `type` and `centralization`, distribute them within the same category region using additional rows or modest horizontal offsets.
* Do not place entities outside the boundaries of their assigned type category.
* The rightmost usable x-coordinate is the endpoint of the existing top horizontal axis arrow.
* No part of any newly created entity box, function circle, or label may extend beyond that limit.

### 3. Row Alignment

* Boxes assigned to the same row must share the same vertical center.
* Align boxes precisely enough that relationships between boxes on the same row can use straight horizontal arrows.
* Use consistent vertical spacing between rows.
* Avoid arbitrary offsets that weaken the meaning of the axes.

### 4. Entity Ordering

Within each type and centralization category:

* Place parent or coordinating organizations before subordinate or implementing organizations when the relationships data establishes a hierarchy.
* Keep closely related organizations near one another.
* Use multiple rows when necessary rather than compressing boxes until they overlap.
* Prefer stable, readable placement over exact symmetry.

## Entity Box Styling

For each record in `ENTITIES_JSON.entities`:

* Draw one rectangle representing the entity.
* Center the value of `entity_name` inside the rectangle.
* Use a consistent default box width and height.
* Increase the width modestly when necessary for long entity names.
* Wrap long entity names across multiple lines rather than creating excessively wide boxes.
* Keep all text within the rectangle with adequate internal padding.
* Use a white or very light fill unless the existing Excalidraw document clearly uses another consistent entity-box style.
* Use black or dark-gray strokes and text.
* Use the Excalidraw normal sans-serif font family.
* Use consistent font size across entity labels unless a modest reduction is required for a very long name.
* Do not reduce text to an unreadable size.
* Bind or position the entity text so it remains centered if the box is moved.
* Store `entity_id` and `entity_name` in an appropriate Excalidraw element metadata field when possible, without invalidating the Excalidraw schema.

## Function Label Rules

Use the binary function fields in each entity record to create numbered function indicators.

### Function Mapping

* `planning_1 = 1` → add circle `1`
* `regulation_2 = 1` → add circle `2`
* `procurement_3 = 1` → add circle `3`
* `design_4 = 1` → add circle `4`
* `construction_5 = 1` → add circle `5`
* `maintenance_6 = 1` → add circle `6`
* `operation_7 = 1` → add circle `7`

Do not add a circle when the corresponding value is `0`.

### Circle Placement

* Place the circles immediately above the entity box near its top-right corner.
* Do not place the circles inside the box.
* When an entity has multiple active functions, arrange the circles in a neat horizontal row.
* Keep consistent spacing between circles.
* Ensure the complete row of circles remains within the chart’s horizontal boundaries.
* When necessary, extend the circles leftward from the top-right corner so they do not exceed the x-axis limit.

### Circle Appearance

* Use a small filled ellipse with equal width and height so it appears as a circle.
* Center the function number in the circle.
* Make the number clearly legible.
* Use the Excalidraw normal sans-serif font family.
* Group each circle and its number with the corresponding entity box and entity-name text.

### Function Colors

Use these exact fill colors:

* `1` Red: `#E53935`
* `2` Orange: `#FB8C00`
* `3` Yellow: `#FDD835`
* `4` Green: `#43A047`
* `5` Blue: `#1E88E5`
* `6` Indigo: `#3949AB`
* `7` Violet: `#8E24AA`

Use:

* White text for circles `1`, `2`, `4`, `5`, `6`, and `7`.
* Dark text for circle `3` when necessary for contrast.

## Relationship Arrow Rules

Use `RELATIONSHIPS_JSON.relationships` as the exclusive source of truth for arrows.

For every relationship record:

* Create one directed arrow.
* Start the arrow at the entity identified by `source_entity_id`.
* End the arrow at the entity identified by `target_entity_id`.
* Confirm that the corresponding source and target boxes exist before creating the arrow.
* Use the IDs as the primary entity-matching mechanism.
* Use the entity names only as a fallback or validation check.
* Do not reverse the source and target.
* Use straight arrows where the source and target are aligned and the path is unobstructed.
* Use sharp elbowed arrows when needed to route around boxes or labels.
* Do not use rounded arrows.
* Bind arrow endpoints to the corresponding source and target rectangles when supported by the Excalidraw structure.
* Attach arrows to the most appropriate side of each box based on relative position.
* Avoid routing arrows through entity boxes.
* Minimize line crossings.
* Avoid drawing arrows directly through function circles or entity labels.
* Give each new arrow a unique valid element ID.
* Store `relationship_id` in an appropriate element metadata field when possible without invalidating the Excalidraw schema.

## Relationship Labels

For every relationship record:

* Use the value of `label` as the arrow label when it is a non-empty string.
* Do not display `description` unless `label` is blank and a short label is necessary for comprehension.
* If `label` is blank, derive a concise label from `relationship_type` only when the relationship would otherwise be unclear.
* Do not place the full relationship description on the diagram.
* Place the label near the midpoint of the arrow.
* Offset the label slightly from the line so the text does not overlap the arrow.
* Use the Excalidraw normal sans-serif font family.
* Keep labels concise and readable.
* Ensure labels do not overlap boxes, other labels, function circles, or unrelated arrows.
* Bind the label to the arrow when supported by the existing Excalidraw structure.

## Hierarchy and Containment

When a relationship has a hierarchy or containment meaning, including relationships such as:

* `contains`
* `supervises`
* `ownership_administration`
* `delegation_of_competency`

reflect that structure visually when practical.

Preferred approaches, in order:

1. Place child entities close to the parent within the appropriate axis regions.
2. Use hierarchy arrows to make the parent-child structure clear.
3. Use modest visual grouping when it does not interfere with the axes.
4. Use true nesting only when it can be implemented without disrupting the existing chart structure.

Do not create complex containers when separate boxes and hierarchy arrows are clearer.

Do not move a child entity into an incorrect centralization or type region merely to place it near its parent.

## Collision Avoidance

Check and correct all of the following:

* Box-to-box overlaps
* Box-to-function-circle overlaps
* Function-circle-to-function-circle overlaps
* Arrow-to-box intersections, except at bound endpoints
* Arrow-to-function-circle intersections
* Arrow-label-to-arrow overlaps
* Arrow-label-to-box overlaps
* Arrow-label-to-function-circle overlaps
* Text extending outside entity boxes
* Any new content extending beyond the existing axes
* Multiple arrows occupying the same exact path when a slight separation would improve readability

Maintain consistent spacing between entities.

When two entities map to similar positions:

* First use an additional aligned row.
* Then use modest horizontal staggering within the same type region.
* Preserve the semantic meaning of both axes.

## Excalidraw JSON Requirements

* Return a complete Excalidraw JSON document, not only the newly created elements.
* Preserve the top-level structure from `EXISTING_EXCALIDRAW_JSON`.
* Preserve all existing elements.
* Preserve existing `appState`, `files`, and other top-level fields unless a small schema-compatible update is required.
* Add only the elements needed for entity rectangles, entity texts, function circles, function-number texts, relationship arrows, and relationship labels.
* Give every new element a unique ID.
* Use valid Excalidraw element types and properties.
* Ensure all element references, bindings, container IDs, bound-element arrays, and group IDs are internally consistent.
* Group each entity rectangle, its text, and its numbered function indicators using a shared `groupIds` value where appropriate.
* Do not use the same element ID more than once.
* Do not create references to missing elements.
* Preserve the Excalidraw document version and source fields unless changing them is required for validity.
* Preserve valid existing `version`, `versionNonce`, `seed`, `updated`, and related properties.
* Generate valid values for those fields on all new elements.
* Do not include JavaScript, comments, Markdown, or explanatory text in the output.
* The response must be parseable directly as JSON.

## Implementation Order

Follow this sequence:

1. Parse `EXISTING_EXCALIDRAW_JSON`.
2. Inspect the existing axes, labels, chart boundaries, category regions, and usable coordinate space.
3. Parse `ENTITIES_JSON`.
4. Parse `RELATIONSHIPS_JSON`.
5. Identify any entity boxes already present and map them to `entity_id` values.
6. Determine the number of entities in each combination of `centralization` and `type`.
7. Place the decentralized bottom row or rows.
8. Place the centralized top row or rows.
9. Place any required intermediary rows.
10. Create or update entity rectangles and entity-name text.
11. Add numbered function circles and function-number text.
12. Create relationship arrows.
13. Add relationship labels.
14. Check all bindings, references, and group IDs.
15. Check for overlaps and adjust positions without changing axis meanings.
16. Validate that every entity is represented exactly once.
17. Validate that every relationship is represented exactly once.
18. Validate the completed object as strict JSON.
19. Return the complete updated Excalidraw JSON only.

## Important Constraints

* Do not remove or replace the existing axes.
* Do not alter the meaning of the axes.
* Do not change the meaning of the entities or relationships data.
* Do not infer extra entities.
* Do not infer extra functions.
* Do not infer extra relationships.
* Do not silently omit entities because the layout is crowded.
* Do not silently omit relationships because routing is difficult.
* Do not return a summary, explanation, Markdown fence, or commentary.
* Do not return a download link.
* Output only the completed Excalidraw JSON object.

## Provided Data

### EXISTING_EXCALIDRAW_JSON

<existing_excalidraw_json>
{{EXISTING_EXCALIDRAW_JSON}}
</existing_excalidraw_json>

### ENTITIES_JSON

<entities_json>
{{ENTITIES_JSON}}
</entities_json>

### RELATIONSHIPS_JSON

<relationships_json>
{{RELATIONSHIPS_JSON}}
</relationships_json>
