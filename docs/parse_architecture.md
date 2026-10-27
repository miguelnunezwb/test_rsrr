# Parse pipeline architecture

This document describes how the RSRS parse pipeline turns source documents into a report section. RSRS is the Roadmap for Safer and Resilient Schools.

The pipeline loads laws and policy files. It splits them into short pieces and builds a knowledge graph. It then retrieves evidence and writes section text. A knowledge graph stores facts as connected items.

This guide follows the September 28, 2026 architecture overview in `presentations/20260928_architecture_overview/`. Model names and prompt versions below match the code in this repo.

## Where the code runs

Notebooks are the main entry points. They live under `notebooks/`.

You can run them in a Databricks browser window. The cluster runs the notebook.

You can also run them from VS Code or Cursor. The Databricks extension connects the editor to volumes, Spark, and SQL. A volume is a file store in Databricks. Spark is the engine that runs data jobs.

Shared settings live in `setup.py`. They name the catalog, the tables, and the volumes. They also name chunk sizes and vector search.

A vector search index finds passages with a similar meaning. Pipeline notebooks load those names with `%run ../../setup`.

## Pipeline overview

```mermaid
flowchart TD
    srcDocs["Source files"] --> ingestion["Ingestion"]
    ingestion --> chunking["Chunking"]
    chunking --> linkkg["LINK-KG"]
    chunking --> vecIdx["Vector index"]
    linkkg --> graphExp["Graph expansion"]
    vecIdx --> retrieval["Retrieval"]
    graphExp --> retrieval
    retrieval --> reporting["Reporting"]
    reporting --> publishing["Markdown and Word"]
```

Each box is a group of notebooks. The sections below walk through them in order.

## Ingestion: document loading

Local PDF, DOCX, and XLSX files sync to a Databricks volume. A manifest tracks which files are present and which have changed. The manifest table is `bronze_documents_manifest`.

Source folders use an ISO 3166-1 alpha-2 country code. Examples are `BF`, `ML`, and `NE`.

To add a country, add a row to `!source_documents/countries.csv`. Then create a matching subfolder. The next run of `20_ingestion/02_load_local_documents` detects it.

## Ingestion: parsing

Parsing uses `ai_parse_document`. That is a built-in Databricks function. It reads PDF, DOCX, and XLSX files.

It extracts page text, tables, and images. Table and image references become `[TABLE:...]` and `[IMAGE:...]` placeholders in the text.

Text pages land in `silver_document_pages`. Spreadsheet rows land in `silver_spreadsheet_sheets`. The notebook is `20_ingestion/03_ingest_and_parse`.

## Ingestion: metadata extraction

Each document gets one language model call through Spark `ai_query`. The model is `databricks-gpt-oss-120b`.

The call extracts the title, the language, and the country code. It also writes a summary. The output table is `silver_documents`. The notebook is `20_ingestion/05_process_docs`.

## Chunking

A chunk is a short piece of a document, with a link back to its source pages. The method name is `page_window_v1`.

The target size is 2,000 characters. That is about 512 tokens for French legal text. The max size is 4,000 characters. A longer page is split first.

Overlap is 250 characters. The end of one chunk is copied onto the start of the next. A fact that sits on a page boundary can still be found.

Oversized pages split before the window fills up. Placeholders such as `[TABLE:...]` and `[IMAGE:...]` stay whole.

The notebook is `30_chunking/06_create_chunks`. Rows go to `silver_docs_chunked`.

Each row has:

- `chunk_id`: a unique id
- `chunk_text`: the chunk, including a heading prefix and the overlap
- `chunking_method`: `page_window_v1`
- `source_location`: the page range and the place in the document
- Core character offsets that skip the heading prefix and the overlap

This table feeds the vector index and LINK-KG.

## What a knowledge graph is

A knowledge graph stores facts as a network.

Nodes are entities. Examples are organizations, laws, and facilities. Edges are named relationships. Examples are `responsible_for`, `finances`, and `located_in`.

The graph can answer a question that spans many documents. Vector search finds passages that sound like the query. The graph finds facts that are connected, even when each document uses different words.

## LINK-KG

LINK-KG is a method for knowledge graphs over long legal text. The source paper is [LINK-KG on arXiv](https://arxiv.org/abs/2510.26486).

The paper extracts a knowledge graph from long legal documents. A prompt cache tracks entity mentions across chunks and resolves them to one canonical form. The same actor with three names becomes one node.

RSRS sources are long legal and policy texts. The same organization may appear as an acronym, an abbreviation, or a French and English spelling. LINK-KG stages A, B, and C follow the paper. Those steps find mentions, map them, and resolve them.

RSRS code lives under `src/rsrs/linkkg/`, `notebooks/40_linkkg/`, and `assets/prompts/linkkg/`. A local research snapshot may sit under `reference/third_party/linkkg/`. Git ignores `reference/`. Do not import that snapshot from production code.

LINK-KG model calls use `databricks-qwen35-122b-a10b`.

```mermaid
flowchart TD
    chunks["silver_docs_chunked"] --> stageA["Stage A: find mentions"]
    stageA --> mentions["silver_linkkg_mentions"]
    mentions --> stageB["Stage B: map entities"]
    stageB --> mappings["silver_linkkg_mappings"]
    stageB --> memory["silver_linkkg_memory"]
    mappings --> stageC["Stage C: resolve names"]
    stageC --> resolved["silver_linkkg_resolved"]
    resolved --> graphExt["Graph extraction"]
    graphExt --> goldE["gold_kg_entities"]
    graphExt --> goldR["gold_kg_relationships"]
```

## Ontology: entity categories

The ontology lists what the system may extract and how those things relate. Source file: `schemas/ontology/20260926_parse_entities_v2.csv`.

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

Each category maps to a question the RSRS report must answer. Stage A uses one prompt per entity type, so each call looks for one kind of thing.

## Ontology: relationship categories

Source file: `schemas/ontology/20260926_parse_relationships.csv`.

- Governance and hierarchy
- Coordination and collaboration
- Planning and program relationships
- Finance and resource flows
- Construction and infrastructure lifecycle
- Infrastructure composition
- Data and information systems
- Risk, exposure, and conditions
- Classification and categorization

## Stage A: named entity recognition

Stage A looks for nine entity types. One prompt runs per type per chunk. The notebook is `40_linkkg/06a_extract_entity_mentions`.

The nine types are:

- Actors
- Instruments
- Programs
- Locations
- Facilities
- Concepts
- Information
- Finance
- Risk

Each mention includes:

- Entity type and sub-type
- Surface form, which is the exact text from the source
- Source span, which is character offsets into the chunk
- A supporting evidence quote

Rows go to `silver_linkkg_mentions`. Overlapping mentions are deduplicated before the write.

## Stage B: entity mapping

Stage B maps each surface mention to a canonical entity. It keeps a versioned identity memory across chunks. The same actor named two ways in two passages becomes one node.

The notebook is `40_linkkg/06b_map_entities`.

Output tables:

- `silver_linkkg_mappings` holds mention-to-entity assignments
- `silver_linkkg_memory` holds versioned snapshots of the identity memory

## Stage C: resolution

Stage C proposes a replacement ledger. The ledger expands abbreviations and merges variant spellings. It records the substitution. `chunk_text` stays as it was parsed.

The notebook is `40_linkkg/06c_resolve_entity_references`. The output table is `silver_linkkg_resolved`.

## Graph extraction

Graph extraction seeds concept nodes from the resolved entities. It then extracts relationship triples from chunk text.

The notebook is `40_linkkg/06d_build_knowledge_graph`. It writes two gold tables:

- `gold_kg_entities`: one row per canonical entity
- `gold_kg_relationships`: one row per accepted relationship

Notebook `40_linkkg/06e_visualize_knowledge_graph` saves one HTML graph per document. Nodes are colored by entity category. Edges show predicates such as `responsible_for`, `finances`, and `located_in`.

## Retrieval: vector search

Notebook `50_retrieval/07_prepare_retrieval_chunks` embeds chunks and syncs the vector index. The index is a searchable catalog of document pages. Its name is `rsrs_dev.parse_docs.qwen3_0_6b_v2`. The embedding model is `databricks-qwen3-embedding-0-6b`. The index is triggered. Writing gold rows does not refresh it. Notebook 07 must call `sync()` when gold content changes, even if the row count looks the same. It then probes by document id. A failed index pipeline stops the run.

Notebook `50_retrieval/08_retrieve` queries that index from the section YAML. A YAML file holds the section questions and writing rules. Queries can include:

- The section question
- Subsection questions
- Paragraph questions
- Optional evidence tier and neighbor passes

Evidence tiers weight results by source type. Legislation ranks above policy, and policy ranks above technical notes. Small law corpora load from gold with SQL. If gold has chunks for a declared tier and retrieval keeps none, notebook 08 fails and does not write the JSON. Results are pooled and deduplicated for each subsection.

## Retrieval: knowledge graph expansion

After vector search, notebook `08_retrieve` can walk the graph from the retrieved chunk ids.

1. Retrieved chunks become seed ids.
2. The notebook looks up those ids in `gold_kg_entities` and `gold_kg_relationships`.
3. It follows edges up to `GRAPH_MAX_HOPS` hops. The notebook default is 2.
4. Linked chunks and graph fact lines are added to the retrieval JSON.

Reporting then sees passage text and structured entity facts. Extract can use those facts as hints.

## Reporting overview

Notebook `60_reporting/09_generate_sections` writes one section from the retrieval JSON. Stage gates live in `PIPELINE_FLAGS`. A stage that is turned off loads its existing Silver file and skips the model.

The active order is extract, coverage, and table. Write and edit come next. Citation ids and the actor list are code steps beside extract.

```mermaid
flowchart LR
    ret["Retrieval JSON"] --> extract["Extract"]
    extract --> citations["Citation registry"]
    citations --> actors["Actors from the graph"]
    actors --> coverage["Coverage"]
    coverage --> tbl["Table"]
    tbl --> write["Write"]
    write --> edit["Edit"]
    edit --> gold["Gold Markdown"]
```

Reporting model calls use `databricks-qwen35-122b-a10b`.

## Prompt templates and the registry

A prompt template is a Markdown file with labeled placeholders. The pipeline fills those placeholders from the section YAML and the retrieved chunks.

The write template receives:

- `{{section_question}}`: the top-level section question
- `{{paragraph_purpose}}`: the purpose of this paragraph
- `{{writing_instructions}}`: how to write the paragraph
- `{{maximum_words}}`: the word cap

`assets/prompts/registry.yml` maps a logical id to a versioned file. Notebooks call `load_prompt("reporting.write")`. The registry line picks the file. Swapping a version is one registry edit.

Active reporting prompts:

- `reporting.extract` points to `extraction/facts_v003.md`
- `reporting.coverage` points to `coverage/assess_v001.md`
- `reporting.table` points to `tables/create_v003.md`
- `reporting.write` points to `writing/write_v004.md`
- `reporting.edit` points to `editing/edit_v002.md`

The older actor registry prompts are retired. Actor rows now come from the knowledge graph.

## From an outline to YAML

The section YAML is the bridge from a human outline to the pipeline. One YAML file exists per report section, under `assets/specifications/sections/`.

A person writes a question. That question becomes a paragraph spec. The paragraph spec drives retrieval.

Retrieved chunks go into extract. Extracted facts go into write. Section prose comes out.

Changing the YAML changes what the pipeline retrieves and writes. A YAML edit is enough.

Each paragraph question becomes a retrieval query. `purpose` and `paragraph_writing_instructions` become prompt context. `maximum_words` caps the output.

Section 2.1 also defines a responsibility matrix in the same YAML file. The table spec works like this:

- `table_question` is the goal for the table stage
- `row_definition` says what counts as one row
- `columns` say what each row must contain
- `position` places the table after a specific paragraph
- `include_sub_sections` says which facts the table may use
- `require_citations: true` requires a source reference on every row

Rows run from National through External. Regional, Local, and School sit in the middle.

## Reporting: extract

Extract pulls structured facts from retrieved chunks. One model call runs per paragraph question. The call receives the question, the chunks, and the scope rules from the YAML.

Each fact includes the actors and a finding. It also includes a source excerpt and a `chunk_id`. Output: `extraction/{country}_{section}_extraction.json`. Prompt id: `reporting.extract`.

## Reporting: citation registry

The citation registry assigns stable ids to facts and citations. This step is code only.

It assigns a stable `fact_id` to each extracted fact. It assigns a three-digit citation id, such as `[001]`. Exact pairs of `chunk_id` and excerpt share one id.

Output: `citations/{country}_{section}_citation_registry.json`.

## Reporting: actors from the graph

After extract, the notebook matches fact actors to `gold_kg_entities`. It writes the actor JSON from those graph matches. This step is code.

Output: `actors/{country}_{section}_actor_registry.json`.

## Reporting: coverage check

Coverage scores how well the retrieved evidence answers each paragraph question. One model call runs per subsection.

Scores run from 0 to 1 in steps of 0.25. A score of 0 means no supporting evidence. A score of 1 means the evidence fully answers the question. Write uses the scores to see which paragraphs are well supported.

Output: `coverage/{country}_{section}_coverage.json`. Prompt id: `reporting.coverage`.

## Reporting: table generation

The table stage builds the institutional responsibility matrix. Actor rows come from the actor list. Function cells use direct source language excerpts from the facts.

Child units roll up to the parent row when the table spec says so. One table is placed after the paragraph named in `position`.

Output: `tables/{country}_{section}_table.json`. Prompt id: `reporting.table`.

## Reporting: writing

Write produces the section prose. It receives subsection facts and coverage scores. It also receives the table and actor introductions.

It writes one paragraph per paragraph spec. It follows `paragraph_writing_instructions` and `maximum_words`. The narrative synthesizes patterns across facts.

Output: `writing/{country}_{section}_write.json`. Prompt id: `reporting.write`.

## Reporting: editing

Edit is a light polish pass. It receives the writing output.

It checks clarity, concision, and consistent actor names. It also checks that citations stay in place. It keeps the facts.

Output: `editing/{country}_{section}_edit.json`. Prompt id: `reporting.edit`.

## Publishing

Notebook `70_publishing/10_assemble_markdown` stitches sections into Gold Markdown with headings and a citation registry. Notebook `11_convert_to_doc` turns Markdown into a Word file with `pypandoc`. Pandoc is the document converter. `pypandoc` is its Python wrapper.

Notebook `12_create_document` assembles the full report document. Notebook `13_create_diagrams` builds institutional diagrams.

Word fits a review process where many people comment on a draft. Markdown stays the intermediate format, so the source is plain text.

A local report editor can also open the Silver edit files in a browser. It runs on your computer. See [How to use the report editor](report_editor.md).

## Change a prompt

1. Write the new prompt file under `assets/prompts/`.
2. Register it with a logical id in `assets/prompts/registry.yml`.
3. Set `status: active`. Use `experimental` for new work.
4. Notebooks select prompts by logical id.

Run `uv run pytest tests/unit -q` before you open a pull request.
