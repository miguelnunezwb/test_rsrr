Update the attached Excalidraw JSON file by adding entity boxes, relationship arrows, and numbered function labels using the attached tables as the source of truth.

Goal
- Keep the existing axes and any existing content already in the Excalidraw file.
- Add the diagram elements from the tables without deleting or reworking the current axes.
- Return valid Excalidraw JSON only.

Input files
1. Existing Excalidraw JSON file
2. Table 1: Entities
3. Table 2: Relationships

General instructions
- Use Table 1 to create one box per entity.
- Use Table 2 to create arrows between entity boxes.
- Preserve a clean layout aligned to the existing axes.
- Do not invent entities, arrows, or labels that are not supported by the tables.
- If an entity already exists in the JSON, update or reuse it instead of duplicating it.
- All font should be "Normal".
- All arrows should be "Sharp".

Layout rules
1. Y position is determined by the `centralization` column in Table 1.
   - `Centralized` entities should be placed in the upper band of the chart.
   - `Decentralized` entities should be placed in the lower band of the chart.
   - Keep entities clearly inside the appropriate vertical region relative to the existing centralization axis.
   - Place the bottom row close to the bottom so there is enough room for all rows and boxes.
   - Build the layout in this order: first the bottom row, then the top row, then align any middle content between them.

2. X position is determined by the `type` column in Table 1.
   - Place entities horizontally according to their type category.
   - Use the existing horizontal axis/categories already present in the file.
   - If the type categories appear left to right, keep entities centered under the correct category.
   - If multiple entities share the same type and same centralization band, stagger them slightly to avoid overlap while keeping them within the same category area.
   - The x-axis limit is the end of the top axis arrow. No part of any box may extend beyond that limit.

3. Row alignment
   - Boxes in the same row must be aligned to the same vertical center (`y` center) so arrows between them can be straight from the center.
   - Use one shared y-center for each row.

Entity box styling
- Draw each entity as a rectangle with the entity name centered inside.
- Use a consistent box size unless a longer name requires a modest width increase.
- Keep stroke and fill simple and readable.
- Use a white or very light fill unless the existing file uses another consistent style.
- Use black or dark gray text.
- Maintain enough padding inside the box for the entity name.
- Use font = "Normal" for all box text.

Function label rules
Use the 0/1 function columns in Table 1 to add small numbered colored circles for each entity.

Interpretation of columns
- `planning_1` -> show circle "1" if value = 1
- `regulation_2` -> show circle "2" if value = 1
- `procurement_3` -> show circle "3" if value = 1
- `design_4` -> show circle "4" if value = 1
- `construction_5` -> show circle "5" if value = 1
- `maintenance_6` -> show circle "6" if value = 1
- `operation_7` -> show circle "7" if value = 1

Circle appearance
- Each function indicator should be a small filled circle with the number centered in it.
- Place these circles just above the entity box at the top-right corner, NOT inside the box.
- If there are multiple circles, arrange them in a neat horizontal row just above the top-right edge of the box.
- Circle size should be small but clearly legible.

Color mapping for numbered circles
- 1 = Red
- 2 = Orange
- 3 = Yellow
- 4 = Green
- 5 = Blue
- 6 = Indigo
- 7 = Violet

Recommended hex colors
- 1 Red: #E53935
- 2 Orange: #FB8C00
- 3 Yellow: #FDD835
- 4 Green: #43A047
- 5 Blue: #1E88E5
- 6 Indigo: #3949AB
- 7 Violet: #8E24AA

Text inside circles
- Use white text for dark circles.
- Use dark text only if needed for legibility on yellow.
- Center the numbers vertically and horizontally within each circle.
- Use font = "Normal" for all numbers inside circles.

Arrow rules
- Use Table 2 Relationships as the source of truth for all arrows.
- Create one directed arrow for each relationship.
- Arrow starts at `source_entity` and ends at `target_entity`.
- Use straight or slightly elbowed connectors depending on what best avoids overlap.
- Keep the layout readable and minimize line crossings.
- All arrows should use the "Sharp" style.

Relationship labels
- Add the `label` text from Table 2 near the corresponding arrow when present.
- If `relationship_type` or `description` is needed for clarity but `label` is blank, prefer `label` first and only use other fields if explicitly useful.
- Place arrow labels near the midpoint of the arrow and offset slightly so they do not sit on top of the line.
- Use font = "Normal" for all relationship labels.

Hierarchy and containment
- If Table 2 includes containment or hierarchy relationships, reflect that visually if possible using nesting or placement.
- If true nesting would disrupt the existing axes or layout, keep separate boxes but place child entities very close to the parent and use a visual grouping approach.
- Do not break the file structure trying to force complex containers if simpler placement is cleaner.

Collision avoidance
- Prevent overlap among boxes, circles, arrow labels, and arrows.
- Maintain consistent spacing between boxes.
- If two entities map to very similar positions, offset them slightly while preserving their correct axis meaning.

Excalidraw output requirements
- Return valid `.excalidraw` JSON.
- Preserve the existing document structure and existing elements.
- Add only the new elements needed for the boxes, circles, texts, and arrows.
- Ensure all new elements have valid ids, groupIds where useful, coordinates, sizes, and style properties.
- Group each entity box with its text and numbered circles using shared groupIds where appropriate.
- Keep the JSON clean and internally consistent.

Implementation order
1. Read existing Excalidraw file
2. Place the bottom row
3. Place the top row
4. Place any middle content between those rows
5. Read Table 1 and create or update entity boxes
6. Add numbered colored function circles based on 0/1 columns
7. Read Table 2 and add arrows and arrow labels
8. Check for overlaps and adjust positions
9. Return the final Excalidraw JSON only

Important constraints
- Do not remove the axes.
- Do not change the meaning of the tables.
- Do not infer extra entities or extra functions.
- Do not output explanation, markdown, or commentary.
- Output only the completed Excalidraw JSON as a file. Do not put output in the chat.