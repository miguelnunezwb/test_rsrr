# Architecture Overview — RSRS Parse Demo

## Presentation outline

### 2026-09-28 | Lauren Dahlin, Data Scientist

Each H2 below is one slide. Bullets and diagram notes go under each heading.

---

## Repository and Running Environments

- **Code:** [github.com/LaurenDahlin1/rsrs-parse-demo-databricks](https://github.com/LaurenDahlin1/rsrs-parse-demo-databricks)
- Run directly in Databricks in a browser window (notebooks execute on the cluster).
- Run semi-locally in VS Code or Cursor, connecting to Databricks volumes, Spark, and SQL via the Databricks extension.
- Some changes are still needed to fully migrate to the World Bank Databricks workspace. Target: EOD 2026-09-30.

---

## Full Architecture

- Image: `images/architecture_overview.png`
- Full pipeline from source docs through ingestion, chunking, LINK-KG, retrieval, reporting, publishing, and DOCX output.

---

## Ingestion: Document Loading

- Local PDFs, DOCX, and XLSX files sync to a Databricks Volume.
- A manifest tracks which files are present and which have changed.
- Output table: `bronze_documents`.
- Source folders are organized by ISO 3166-1 alpha-2 country code (e.g. `BF`, `ML`, `NE`).
- Adding a country means adding a row to `!source_documents/countries.csv` and creating a matching subfolder.
- Notebook: `20_ingestion/02_load_local_documents`.

---

## Ingestion: Parsing

- Uses `ai_parse_document`, a Databricks built-in function.
- Handles PDF, DOCX, and XLSX formats.
- Extracts page text, tables, and images.
- Table and image references become `[TABLE:...]` and `[IMAGE:...]` placeholders in the text.
- Output tables: `silver_document_pages` (text) and `silver_spreadsheet_sheets` (spreadsheet rows).
- Notebook: `20_ingestion/03_ingest_and_parse`.

---

## Ingestion: Metadata Extraction

- One LLM call per document using Spark `ai_query`.
- Model: `databricks-gpt-oss-120b`.
- Extracts: document title, language, country code, and summary.
- Output table: `silver_documents`.
- Notebook: `20_ingestion/05_process_docs`.

---

## Chunking: Strategy

- Method: `page_window_v1`.
- Target chunk size: 2,000 characters (~512 tokens for French legal text).
- Max chunk size: 4,000 characters to cap dense pages.
- Overlap: 250 characters of trailing text appended to the next chunk so facts at page boundaries stay retrievable.
- Oversized pages split before the window accumulates.
- `[TABLE:...]` and `[IMAGE:...]` placeholders are never broken mid-token.
- Notebook: `30_chunking/06_create_chunks`.

---

## Chunking: Output

- Output table: `silver_docs_chunked`.
- Each row contains:
  - `chunk_id`: unique identifier
  - `chunk_text`: full text including heading prefix and overlap
  - `chunking_method`: `page_window_v1`
  - `source_location`: page range and document position
  - Core character offsets that exclude the heading prefix and overlap
- This table feeds both the vector index and LINK-KG.

---

## What Is a Knowledge Graph?

- A knowledge graph stores facts as a network.
- **Nodes** are entities: organizations, laws, facilities, programs, locations.
- **Edges** are named relationships: `responsible_for`, `finances`, `located_in`.
- The graph lets you ask questions that span many documents and many passages.
- Compare to vector search:
  - Vector search finds passages that *sound similar* to a query.
  - A knowledge graph finds facts that are *structurally connected*, for example, all actors who `responsible_for` a construction process, regardless of how each document phrases it.

---

## LINK-KG: The Paper

- **Paper:** "LINK-KG: LLM-Driven Coreference-Resolved Knowledge Graphs for Human Smuggling Networks"
- **URL:** [arxiv.org/abs/2510.26486](https://arxiv.org/abs/2510.26486)
- **What it does:** extracts knowledge graphs from long, unstructured legal case documents using a modular, LLM-guided pipeline.
- **Core idea:** a type-specific Prompt Cache tracks entity mentions across chunks and resolves them to canonical forms, so the same actor named three different ways becomes one node in the graph.
- **Results:** reduces node duplication by 45% and noisy nodes by 32% compared to GraphRAG and CORE-KG baselines.

**Why it fits this project:**

- Source documents are long, unstructured legal and policy texts: laws, decrees, ministry organization texts, donor project documents.
- Those documents have the same entity ambiguity problem: acronyms, abbreviations, and alternate spellings across French and English.
- The three-stage structure (NER, entity mapping, resolution) maps onto Stages A, B, and C.

---

## LINK-KG: The Ontology — Entity Categories

*Layout: `.smaller` class. 12-row table only.*

The ontology defines what the system can extract and how entities relate.

| # | Category |
|---|---|
| 1 | Institutional Actor |
| 2 | Governing Instrument |
| 3 | Program / Project |
| 4 | Location |
| 5 | Facility / Asset |
| 6 | Responsibility Concept |
| 7 | Information Resource / System |
| 8 | Financial Resource / Mechanism |
| 9 | Process / Transaction Concept |
| 10 | Infrastructure Attribute / Condition |
| 11 | Risk / Event / Context |
| 12 | Stakeholder / Beneficiary |

Source: `schemas/ontology/20260926_parse_entities_v2.csv`

---

## LINK-KG: The Ontology — Relationship Categories

Nine relationship categories:

- Governance and hierarchy
- Coordination and collaboration
- Planning and program relationships
- Finance and resource flows
- Construction and infrastructure lifecycle
- Infrastructure composition
- Data and information systems
- Risk, exposure, and conditions
- Classification and categorization

Source: `schemas/ontology/20260926_parse_relationships.csv`

---

## LINK-KG: Why These Categories?

*Layout: `.smaller` class. Table of category to report question.*

Each category maps to a question the RSRS report must answer. Each category has a dedicated Stage A prompt that looks only for that entity type, keeping each extraction task focused.

---

## LINK-KG: Stage Overview

- Image: `images/linkkg_stages.png`
- Model: `databricks-qwen35-122b-a10b` across all stages.

---

## LINK-KG: Stage A — Named Entity Recognition

- Runs 9 categories: actors, instruments, programs, locations, facilities, concepts, information, finance, risk.
- One LLM prompt per entity category per chunk.
- Each mention includes:
  - Entity type and sub-type
  - Surface form (exact text from the source)
  - Source span (character offsets into the chunk)
  - Supporting evidence quote
- Output table: `silver_linkkg_mentions` (overlap-deduplicated before writing).

---

## LINK-KG: Stage B — Entity Mapping

- Maps each surface mention to a canonical entity.
- Builds a versioned **identity memory** across chunks so the same actor named differently in two passages merges into one canonical node.
- Output tables:
  - `silver_linkkg_mappings`: mention-to-entity assignments
  - `silver_linkkg_memory`: versioned snapshots of the identity memory

---

## LINK-KG: Stage C — Resolution

- Proposes a replacement ledger to normalize surface forms.
- Examples: abbreviations expanded to full names, variant spellings merged.
- The ledger never overwrites `chunk_text`. It only records what should be substituted.
- Output table: `silver_linkkg_resolved`.

---

## LINK-KG: Graph Extraction

- Seeds concept nodes from the resolved entities.
- Extracts relationship triples from chunk text.
- Projects to two gold tables:
  - `gold_kg_entities`: one row per canonical entity
  - `gold_kg_relationships`: one row per accepted relationship triple

---

## LINK-KG: Knowledge Graph

- Image: `images/kg_CADDE.jpg`
- Nodes are colored by entity category.
- Edges show relationship predicates (e.g. `responsible_for`, `finances`, `located_in`).

---

## Retrieval: Vector Search

- Vector index: `rsrs_dev.parse_docs.qwen3_0_6b_v2`.
- Embedding model: `databricks-qwen3-embedding-0-6b`.
- Queries come from the section YAML:
  - Section question
  - Sub-section questions
  - Paragraph questions
  - Optional evidence-tier and neighbor passes
- Evidence tiers weight results by source type (legislation > policy > technical).
- Results are pooled and deduplicated across all query types for each sub-section.
- Notebook: `50_retrieval/08_retrieve`.

---

## Retrieval: Knowledge Graph Expansion

- After vector search, the pipeline walks the graph from the retrieved chunk IDs.
- **How it works:**
  1. Retrieved chunks become seed IDs.
  2. The pipeline looks up those IDs in `gold_kg_entities` and `gold_kg_relationships`.
  3. It follows graph edges up to `GRAPH_MAX_HOPS` hops.
  4. Linked chunks and structured graph fact lines are appended to the retrieval JSON.
- The reporting stage receives both passage text and machine-readable entity facts.
- This lets the LLM write about actor roles with structured evidence, not just similar text.

---

## Reporting: Pipeline Overview

- Image: `images/reporting_pipeline.png`
- All stages are controlled by per-section stage gates in `PIPELINE_FLAGS`.
- A disabled stage loads its existing Silver artifact rather than calling the model.
- Notebook: `60_reporting/09_generate_sections`.

---

## Prompt Templates and the Registry

A prompt template is a Markdown file with labelled placeholder sections. The pipeline fills those sections at runtime from the section YAML and retrieved chunks.

**Example: the `reporting.write` template receives from the YAML:**

- `{{section_question}}`: the top-level section question
- `{{paragraph_purpose}}`: the purpose field for this paragraph
- `{{writing_instructions}}`: the paragraph writing instructions
- `{{maximum_words}}`: the word cap

**The prompt registry** (`assets/prompts/registry.yml`) maps logical IDs to versioned files. Notebooks call `load_prompt("reporting.write")`, never a file path. Swapping a prompt version requires one line in the registry, not a code change.

Prompt files live under `assets/prompts/reporting/`:

- `reporting.extract` → `extraction/facts_v003.md`
- `reporting.actors` → `actor_registry/build_v001.md`
- `reporting.coverage` → `coverage/assess_v001.md`
- `reporting.table` → `tables/create_v002.md`
- `reporting.write` → `writing/write_v003.md`
- `reporting.edit` → `editing/edit_v002.md`

---

## From Outline to YAML: The Concept

The section YAML is the bridge between human intent and the pipeline.

```
Human writes a question
    ↓
Question goes into a paragraph spec in the YAML
    ↓
Paragraph spec drives retrieval queries
    ↓
Retrieved chunks go into the extract prompt
    ↓
Extracted facts go into the write prompt
    ↓
Section prose appears in the output
```

- One YAML file per report section.
- The YAML holds questions, writing instructions, word limits, table definitions, and evidence tiers.
- Changing the YAML changes what the pipeline retrieves and writes. No code change needed.

---

## From Outline to YAML: The Human Outline

*Layout: two columns. Left column: the human outline text at very small font. Right column: annotations.*

**Left column (very small font) — exact Guinea draft outline text:**

Section 2.1a — School Infrastructure Institutional Framework

> **First paragraph:** Identification of the main actors at the national/central level and description of their main roles and specific responsibilities related to SI.
>
> ***Question:*** *What are the national/central level actors' roles and responsibilities based on their institutional mandate?*
>
> | **Paragraph** | **Main purpose** | **Questions it answers** |
> |---|---|---|
> | **1. Legal and institutional foundation** | Identifies the legal frameworks governing education management and explains how responsibilities are assigned across levels of government. | What laws, regulations, and policy instruments define national-level responsibilities for school infrastructure? |
>
> **Sample paragraph (Peru):** *"Existen dos marcos normativos donde se establecen los roles y funciones para la gestión educativa. Uno está dado por el conjunto de normas que regula la gestión descentralizada del servicio público en general… El otro está dado por las leyes y normas sectoriales, principalmente a través de la LGE y su Reglamento, y el Reglamento de Organización y Funciones del MINEDU (ROF)."*

**Right column:**

Each question becomes:
- A `paragraph_questions` entry in the YAML, used as a retrieval query
- A paragraph spec with purpose, writing instructions, and word limit
- A prompt context block fed to Extract and Write

The sample paragraphs show analysts what the expected output looks like.
Source: `SIRS_Guinea_Report_Draft.docx`

---

## From Outline to YAML: Example

*Layout: `.smaller` class. YAML code block at `0.72em`. Scroll if needed.*

**Section:** `2_1_v2.yml`, sub-section `national_central_mandates`, paragraph `central_legal_instruments`

- Each `paragraph_question` becomes a retrieval query.
- `purpose` and `paragraph_writing_instructions` become prompt context.
- `maximum_words` caps the output.
- `requires_institution_actor` filters out individual role actors.

---

## From Outline to YAML: Table Definition (Pt. 1)

*Layout: `.smaller` class. YAML code block at `0.72em`. Scroll if needed.*

Section 2.1 defines a responsibility matrix. The table spec lives in the same YAML file.

---

## From Outline to YAML: Table Definition (Pt. 2)

**How the pipeline uses the table spec:**

- `table_question` is the prompt goal for the Table stage.
- `row_definition` tells the model what counts as one row. Sub-units roll up to their parent institution.
- `columns` define what the model must fill in for each row.
- `position` places the rendered table after a specific paragraph in the output.
- `include_sub_sections` tells the Table stage which facts to draw from.
- `require_citations: true` forces every row to carry a source reference.
- Rows are ordered: National, Regional, Local, School, External.

---

## Reporting: Extract

- **Purpose:** pull structured facts from retrieved chunks.
- One LLM call per paragraph question.
- Each call receives the paragraph question, retrieved chunks, and scope rules from the YAML.
- Each fact includes: actors, a finding, a source excerpt, and a `chunk_id`.
- Model: `databricks-gpt-5-4-mini`.
- Output: `extraction/{country}_{section}_extraction.json`.
- Prompt: `reporting.extract` → `assets/prompts/reporting/extraction/facts_v003.md`

---

## Reporting: Citation Registry

- **Purpose:** assign stable, deterministic IDs to facts and citations.
- No model call. This is a code-only step.
- Assigns stable `fact_id` values to each extracted fact.
- Assigns deterministic three-digit citation IDs (e.g. `[001]`).
- Deduplicates exact `(chunk_id, excerpt)` pairs before assigning IDs.
- Output: `citations/{country}_{section}_citation_registry.json`.

---

## Reporting: Actor Registry

- **Purpose:** build a canonical list of actors for the responsibility table. This step may be removed now that the knowledge graph provides structured actor data.
- Builds actor entries from extracted actor names plus the full chunk pool.
- Resolves individual role actors onto their parent institution.
- Extends the citation registry with gloss citations for actor introductions.
- Model: `databricks-gpt-5-4-mini`.
- Output: `actors/{country}_{section}_actor_registry.json`.
- Prompt: `reporting.actors` → `assets/prompts/reporting/actor_registry/build_v001.md`

---

## Reporting: Coverage Check

- **Purpose:** score how well the retrieved evidence answers each paragraph question.
- One LLM call per sub-section.
- Scores each paragraph question: 0, 0.25, 0.5, 0.75, or 1.
- A score of 0 means no supporting evidence was found.
- A score of 1 means the evidence fully answers the question.
- The Write stage uses coverage scores to know which paragraphs to write confidently and which to flag.
- Model: `databricks-gpt-5-4-mini`.
- Output: `coverage/{country}_{section}_coverage.json`.
- Prompt: `reporting.coverage` → `assets/prompts/reporting/coverage/assess_v001.md`

---

## Reporting: Table Generation

- **Purpose:** build the institutional responsibility matrix.
- Actor rows come from the actor registry.
- Function cells are filled with direct source-language excerpts from the facts.
- Sub-units of an institution roll up to the parent row.
- One table per section, positioned after the last paragraph of the relevant sub-sections.
- Model: `databricks-gpt-5-4-mini`.
- Output: `tables/{country}_{section}_table.json`.
- Prompt: `reporting.table` → `assets/prompts/reporting/tables/create_v002.md`

---

## Reporting: Writing

- **Purpose:** produce the section prose.
- Receives sub-section facts, paragraph coverage scores, table output, and actor introductions.
- Writes one paragraph per paragraph spec in the section YAML.
- Follows `paragraph_writing_instructions` and `maximum_words` from the YAML.
- Narrative synthesizes patterns across facts rather than listing each table row.
- Model: `databricks-gpt-5-4-mini`.
- Output: `writing/{country}_{section}_write.json`.
- Prompt: `reporting.write` → `assets/prompts/reporting/writing/write_v003.md`

---

## Reporting: Editing

- **Purpose:** light polish pass on the written text.
- Receives only the writing output, not the spec, facts, or registry.
- Checks for: clarity, concision, consistent actor naming, citation preservation.
- Does not re-research or change facts.
- Model: `databricks-gpt-5-4-mini`.
- Output: `editing/{country}_{section}_edit.json`.
- Prompt: `reporting.edit` → `assets/prompts/reporting/editing/edit_v002.md`

---

## Outputs: Markdown to Word

*Layout: `.smaller` class. Two columns.*

**Left column:**

Pipeline output chain:
- `09_generate_sections` → Gold Markdown (`.md` per country and section)
- `10_assemble_markdown` → stitches sections with headings and a citation registry
- `11_convert_to_doc` → Markdown to DOCX via `pypandoc` (a Python wrapper for Pandoc)

Why Word?
- The World Bank workflow involves many people editing and commenting on draft text.
- Word is the shared standard for that review process.
- Markdown as the intermediate format means the source is plain text, diffable in git, and model-friendly.

**Right column:**

Workflow:
- Analyst checks citations and edits text in the DOCX.
- Edited DOCX files are ingested by a separate front end for distribution in a web-friendly format.

Future option: bespoke front end. A custom front end could replace the DOCX step. Benefits:
- Structured review with per-paragraph comments tied to source citations
- Direct re-generation of individual sections without re-running the full pipeline
- Richer navigation across countries and sections

---

## How to Fork and Contribute (Pt. 1)

**Setup:**

```bash
git clone <repo-url>
cd rsrs-parse-demo-databricks
uv sync --group dev
uv run pytest tests/unit -q
```

**Add a country:**

1. Add a row to `!source_documents/countries.csv` with the ISO code and country name.
2. Create a matching subfolder under `!source_documents/`.
3. The pipeline detects the new country on the next run of `02_load_local_documents`.

---

## How to Fork and Contribute (Pt. 2)

**Add or update a prompt:**

1. Write the new prompt file under `assets/prompts/`.
2. Register it with a logical ID in `assets/prompts/registry.yml`.
3. Set `status: active` (or `experimental` for new work).
4. Notebooks select prompts by logical ID, never by file path.

**Open a pull request:**

- Run tests before opening a PR: `uv run pytest tests/unit -q`.

---

## Full Architecture

- Image: `images/architecture_overview.png`
- Closing slide repeating the full pipeline diagram.
