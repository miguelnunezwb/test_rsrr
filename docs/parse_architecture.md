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

Local PDF, DOCX, and XLSX files sync to a Databricks volume. Notebook 03 discovers files on the volume and assigns each one a stable `document_id`.

Source folders use `{step}/{CODE}/`. Country comes from the `{CODE}/` folder. Examples are `BJ`, `ML`, and `NE`.

Step number comes from `step_N_.../`. Example: `step_2_school_infra_policy` stores `step_number = 2`.

To add a country, add a row to `!source_documents/countries.csv`. Then create a matching subfolder. The next run of `20_ingestion/02_load_local_documents` detects it.

Retrieval keeps `section_id` for writing. It uses `step_number` to choose which documents to search. Format history lives in [version notes for text generation](version_notes/text_generation.md).

## Ingestion: parsing

Parsing uses `ai_parse_document`. That is a built-in Databricks function. It reads PDF, DOCX, and XLSX files.

It extracts page text, tables, and images. Table and image references become `[TABLE:...]` and `[IMAGE:...]` placeholders in the text.

Text pages land in `silver_document_pages`. Spreadsheet rows land in `silver_spreadsheet_sheets`. The notebook is `20_ingestion/03_ingest_and_parse`.

## Ingestion: metadata extraction

Each new document gets two language model calls through Spark `ai_query`. The model is `databricks-qwen35-122b-a10b`.

The first call extracts the title, the language, and the source type. It also writes a summary.

The second call reads the first pages and extracts `document_date`. Country comes from the source folder, not from the model.

The output table is `silver_documents`. The notebook is `20_ingestion/05_process_docs`.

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

RSRS sources are long legal and policy texts. The same organization may appear as an acronym, an abbreviation, or a spelling that differs between documents. LINK-KG stages A, B, and C follow the paper. Those steps find mentions, map them, and resolve them.

The pipeline keeps the French source text. Mentions, names, and citation locators stay in French. The pipeline aims for few model calls. Code does the work that code can do, and a model call happens only when judgment is needed.

RSRS code lives under `src/rsrs/linkkg/`, `notebooks/40_linkkg/`, and `assets/prompts/linkkg/`. A local research snapshot may sit under `reference/third_party/linkkg/`. Git ignores `reference/`. Do not import that snapshot from production code.

LINK-KG model calls use `databricks-qwen35-122b-a10b`.

Stages A, B, and D call the model. Stage C is code only.

```mermaid
flowchart TD
    chunks["silver_docs_chunked"] --> stageA["Stage A: find mentions"]
    stageA --> mentions["silver_linkkg_mentions"]
    mentions --> stageB["Stage B: map entities"]
    stageB --> mappings["silver_linkkg_mappings"]
    stageB --> memory["silver_linkkg_memory"]
    stageB --> goldE["gold_kg_entities"]
    mappings --> stageC["Stage C: local replacement ledger (no model)"]
    stageC --> resolved["silver_linkkg_resolved"]
    resolved --> graphExt["Graph extraction"]
    graphExt --> goldR["gold_kg_relationships"]
```

## Ontology: entity categories

The ontology lists what the system may extract and how those things relate. Source file: `schemas/ontology/20261116_parse_entities_v3.csv`.

Each row has three step flags: `extract_step_2`, `extract_step_3`, and `extract_step_4`. A flag says whether that entity type is extracted for documents of that writing step. Step 2 feeds report section 3, step 3 feeds section 4, and step 4 feeds section 5. A document with a missing or unsupported step gets no model call, and the notebook prints the reason.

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

Each category maps to a question the RSRS report must answer. The default category preset is `pilot_four`: Institutional Actor, Governing Instrument, Program / Project, and Responsibility Concept. The preset `actors_only` runs Institutional Actor alone. Notebooks 06a to 06d check that they use the same categories.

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

Stage A finds entity mentions in each chunk. The notebook is `40_linkkg/06a_extract_entity_mentions`.

One request runs per pack per selected category. A pack holds up to four adjacent chunks (`STAGE_A_PACK_SIZE`). A pack never mixes documents, writing steps, or categories. The chunks are ordered by `chunk_order` when the table has it, then `page_start`, then `chunk_char_start`. The last pack of a document may hold one to three chunks.

A request lists the entity types that are enabled for the document's step once, followed by an ordered `passages` list. The model must return one result for every passage, with an empty `mentions` list when a passage has none. Offsets count from the start of that passage's text. Sibling types, such as the kinds of actor, share one request.

The code checks the whole answer before it accepts any mention. An answer is unusable when it omits a passage, returns an unknown or repeated chunk id, uses a type that is disabled for the step, An unusable pack is retried as one unit. A surface that is not in its own passage is different. The model made it up, reworded it, or filed it under the wrong passage. The code drops that one mention and counts it as `bad_span`. The rest of the pack stays usable. A usable answer is split back into ordinary per-chunk mention rows, so Stage B does not see packs.

The notebook prints a call plan before it calls the model. The plan shows the source chunks, the packs, the pack-size distribution, the calls by category, and the chunks it skips. `BATCH_SIZE` sets how many packed requests run at once. It does not change the number of model calls. Only `STAGE_A_PACK_SIZE` does.

Each mention includes:

- Entity type and sub-type
- Surface form, which is the exact text from the source
- Source span, which is character offsets into the chunk
- A supporting evidence quote

Rows go to `silver_linkkg_mentions`. Overlapping mentions are deduplicated before the write.

## Model responses and resume

Every model call goes through a response store. A request key identifies a call. It is a hash (a fixed fingerprint) of the stage, the source, the step, the ontology selection, the rendered prompt, the model, the settings, and the memory version. For Stage A the source is the whole pack, so changing one chunk changes only the key of the pack that holds it.

The store saves the raw answer before the code parses it. A rerun with the same key reuses the saved answer and makes no call. A call that failed to parse is saved too, so the notebook can retry it without paying for the first call again. Each answer has a status: `success`, `empty`, `parse_failed`, or `request_failed`.

A completion row marks a finished document and holds a version key. A document is skipped only when its completion row matches the current version key. A change to the prompt, the ontology, or the upstream identity registry changes the key and runs the document again.

## Stage B: entity mapping

Stage B maps each mention to a canonical entity. It keeps an identity memory across chunks. The same actor named two ways in two passages becomes one node.

The notebook is `40_linkkg/06b_map_entities`. Code runs first. A model runs only on what code cannot settle.

1. Code applies rules. It matches a controlled concept, an exact full name, a new full name that the text attests, and an acronym that the text defines.
2. For the rest, code builds a short list of about five candidates. The model picks one existing entity, a new entity, or `unresolved`.
3. When the short list is not enough, the model may ask for the full registry. The registry fallback lists up to 25 candidates and gets one retry.

Code mints the stable entity IDs. The model never makes an ID.

An exact full name matches across documents of the same country. An acronym joins an entity in another document only when the evidence supports it. That is how *CADDE* and *CAD/DE* for the same Mali actor end up as one node.

Stage B publishes the identity results:

- `silver_linkkg_mappings` holds mention-to-entity assignments
- `silver_linkkg_memory` holds versioned snapshots of the identity memory
- `gold_kg_entities` and `gold_kg_entity_mentions` hold the final entities and mention links

A document's rows are replaced in one atomic write. A later merge keeps the chunk ids that other documents contributed.

## Stage C: local replacement ledger

Stage C makes no model call. The notebook is `40_linkkg/06c_resolve_entity_references`. The output table is `silver_linkkg_resolved`.

For each mention, code builds a replacement ledger from the entity's final French name and the mention's character offsets. The ledger records what a later stage may substitute. It skips a mention when it is unresolved, when the span does not match the chunk text, when it overlaps an earlier span, or when the name is unchanged. A controlled concept keeps its source wording.

The notebook hashes `silver_docs_chunked.chunk_text` before and after, and it stops if the hash changes. A chunk's `chunk_text` stays as it was parsed. The old prompt `linkkg.stage_c.resolve` is no longer used.

## Graph extraction

Graph extraction extracts relationship triples from chunk text. It reads the final entities from the identity memory and the replacement ledgers from `silver_linkkg_resolved`. A ledger with a failed check is ignored, and the original text is used.

The notebook is `40_linkkg/06d_build_knowledge_graph`. It uses the response store, so a rerun reuses saved answers. A chunk that fails blocks the publish for its document.

It writes `gold_kg_relationships`, with one row per accepted relationship. It also writes the controlled concept entities, because only this stage sees them as edge endpoints. Notebook 06b owns every other entity row in `gold_kg_entities`.

Notebook `40_linkkg/06e_visualize_knowledge_graph` saves one HTML graph per document. Nodes are colored by entity category. Edges show predicates such as `responsible_for`, `finances`, and `located_in`.

## Retrieval: vector search

Notebook `50_retrieval/07_prepare_retrieval_chunks` embeds chunks and syncs the vector index. The index is a searchable catalog of document pages. Its name is `prd_datascience_gfdrrsirshirs.sirs.qwen3_0_6b_v3`. It lives on the vector search endpoint `gfdrr_sirs_vector_db`. Notebook 07 creates the index on the first run when the flag `ENABLE_INDEX_CREATION_FALLBACK` is true. The embedding model is `databricks-qwen3-embedding-0-6b`. The index is triggered. Writing gold rows does not refresh it. Notebook 07 must call `sync()` when gold content changes, even if the row count looks the same. It then probes by document id. A failed index pipeline stops the run.

Notebook `50_retrieval/08_retrieve` queries that index from the section YAML. A YAML file holds the section questions and writing rules. It reads countries, sections, and knowledge graph mode from `retrieval_and_generation.yml`.

Each query filters by country and `step_number`. Queries can include:

- The section question
- Subsection questions
- Paragraph questions
- Optional evidence tier and neighbor passes

Evidence tiers weight results by source type. Legislation ranks above policy, and policy ranks above technical notes. Small law corpora load from gold with SQL. If gold has chunks for a declared tier in that writing step and retrieval keeps none, notebook 08 fails and does not write the JSON.

A country and writing step with zero gold documents is different. Notebook 08 skips search for every section on that step. It still writes the retrieval JSON with `no_documents_for_step` set to true. Results are pooled and deduplicated for each subsection.

## Retrieval: knowledge graph expansion

Countries, sections, knowledge graph mode, and the reporting model sit in `assets/specifications/retrieval_and_generation.yml`. Notebooks 08 through 11 load that file. Change the YAML, not the lists in those notebooks.

Allowed modes:

- `none`: vector search only. No LINK-KG tables.
- `identity`: 06a and 06b. Actor matching on. Graph expansion off.
- `graph`: 06a, 06b, and 06d. Graph expansion and graph facts on.

Each run copies the resolved flags onto the retrieval JSON and onto `run.json`.

After vector search, notebook `08_retrieve` can add parent passages and walk the graph from the retrieved chunk ids. The parent pass runs first. The YAML mode must be `graph` or that pass stays off.

### Where expansion runs

The section YAML decides. A sub-section, paragraph, or table may set this field:

```yaml
retrieval:
  graph_expansion:
    enabled: true
    max_hops: 1
```

A missing field means off. `enabled` must be true or false. `max_hops` must be a whole number from 1 to 3, and the default is 1. A paragraph or table setting overrides the sub-section setting. Step 2.2 of notebook 08 checks the field and stops the run on a bad value. Publishing and the report editor ignore the field.

Today `assets/specifications/sections/3_1.yml` turns expansion on for three mandate paragraphs and one mandate table. `GRAPH_MAX_HOPS` in the notebook is a ceiling. The hops that a policy asks for never go above it.

### How a sub-section expands

1. A seed is a unique chunk found by an ordinary or evidence tier search. Neighbour, parent, and graph hits are never seeds.
2. The graph tables load only when some seed is allowed to expand.
3. The walk follows edges up to the allowed hops, using prebuilt indexes.
4. The character budget is `GRAPH_CHAR_SHARE` times the characters of the unique seeds. A chunk that is already present is dropped before it is charged.
5. One AI Search query, limited to the candidate chunk ids, ranks the candidates. If it fails, the walk order is used.
6. Added chunks must pass the same rule as seeds: country, step, chunking method, and tier source types.
7. Each added chunk records the real seed chunk and seed paragraph that reached it.

Graph fact lines are kept only when their source chunk is kept.

### Parent passages

When `knowledge_graph.mode` is `graph`, confirmed parents add the chunks of a confirmed `part_of` parent. Likely-parent mode can add same-document context that is not confirmed. It is `off` in every current mode. The value `heading` compares section headings only. The value `heading_and_names` also compares entity names.

Reporting then sees passage text and structured entity facts. Extract can use those facts as hints.

Notebook `07_prepare_retrieval_chunks` builds `gold_retrieval_chunks_hier` only when `ENABLE_HIER_ENRICHMENT` is true. Only the hierarchy-aware index reads that table.

## Reporting overview

Notebook `60_reporting/09_generate_sections` writes one section from the retrieval JSON. Stage gates live in `PIPELINE_FLAGS`. A stage that is turned off loads the matching file from the latest reporting run and copies it into the new run folder.

When retrieval JSON has `no_documents_for_step` set to true, notebook 09 skips the models. It writes placeholder paragraph text so a person can add research later. The sentence is `No documents are currently available for this analysis.` `run.json` stores the same skip flag.

Each notebook 09 execution writes a folder under `gold_artifacts/reporting/{run_id}/`. On Databricks Runtime that root is the Unity Catalog volume. Locally it is `.local_data/gold_artifacts`. Country and section live in the path. Stage files use short names such as `edit.json`. `run.json` stores the full prompt text and the full section YAML. `latest.json` points readers at the newest finished run.

Notebook 09 also writes `{run_id}/{country}/sources.json`. That file lists every uploaded document for each writing step. It also lists which report sections retrieved chunks from that document. An empty section list means retrieval did not match.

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

Notebook 09 reads `reporting.model` from `retrieval_and_generation.yml` and writes it to `run.json` as `stage_models`.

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

Section 3.1 also defines a responsibility matrix in the same YAML file. The table spec works like this:

- `table_question` is the goal for the table stage
- `row_definition` says what counts as one row
- `columns` say what each row must contain
- `position` places the table after a specific paragraph
- `include_sub_sections` says which facts the table may use
- `require_citations: true` requires a source reference on every row

Rows run from National through External. Regional, Local, and School sit in the middle.

## Reporting: extract

Extract pulls structured facts from retrieved chunks. One model call runs per paragraph question. The call receives the question, the chunks, and the scope rules from the YAML.

Each fact includes the actors and a finding. It also includes a source excerpt and a `chunk_id`. Output: `{run}/{country}/{section}/extraction.json`. Prompt id: `reporting.extract`.

## Reporting: citation registry

The citation registry assigns stable ids to facts and citations. This step is code only.

It assigns a stable `fact_id` to each extracted fact. It assigns a three-digit citation id, such as `[001]`. Exact pairs of `chunk_id` and excerpt share one id.

Output: `{run}/{country}/{section}/citation_registry.json`.

## Reporting: actors from the graph

After extract, the notebook matches fact actors to `gold_kg_entities`. It writes the actor JSON from those graph matches. This step is code.

Output: `{run}/{country}/{section}/actor_registry.json`.

## Reporting: coverage check

Coverage scores how well the retrieved evidence answers each paragraph question. One model call runs per subsection.

Scores run from 0 to 1 in steps of 0.25. A score of 0 means no supporting evidence. A score of 1 means the evidence fully answers the question. Write uses the scores to see which paragraphs are well supported.

Output: `{run}/{country}/{section}/coverage.json`. Prompt id: `reporting.coverage`.

## Reporting: table generation

The table stage builds the institutional responsibility matrix. Actor rows come from the actor list. Function cells use direct source language excerpts from the facts.

Child units roll up to the parent row when the table spec says so. One table is placed after the paragraph named in `position`.

Output: `{run}/{country}/{section}/table.json`. Prompt id: `reporting.table`.

## Reporting: writing

Write produces the section prose. It receives subsection facts and coverage scores. It also receives the table and actor introductions.

It writes one paragraph per paragraph spec. It follows `paragraph_writing_instructions` and `maximum_words`. The narrative synthesizes patterns across facts.

Output: `{run}/{country}/{section}/write.json`. Prompt id: `reporting.write`.

## Reporting: editing

Edit is a light polish pass. It receives the writing output.

It checks clarity, concision, and consistent actor names. It also checks that citations stay in place. It keeps the facts.

Output: `{run}/{country}/{section}/edit.json`. Prompt id: `reporting.edit`.

## Publishing

Notebook `70_publishing/09b_import_editor_lakebase` copies reporting JSON into Lakebase for the report editor app. A local kernel copies the newest volume run into `.local_data` first. Notebook `10_assemble_markdown` stitches sections into Gold Markdown with headings and a citation registry. Notebook `11_convert_to_doc` turns Markdown into a Word file with `pypandoc`. Pandoc is the document converter. `pypandoc` is its Python wrapper.

Notebook `12_create_document` assembles the full report document. Notebook `13_create_diagrams` builds institutional diagrams.

Word fits a review process where many people comment on a draft. Markdown stays the intermediate format, so the source is plain text.

The Databricks report editor reads that Lakebase state in the browser. See [How to use the report editor](report_editor.md).

## Change a prompt

1. Write the new prompt file under `assets/prompts/`.
2. Register it with a logical id in `assets/prompts/registry.yml`.
3. Set `status: active`. Use `experimental` for new work.
4. Notebooks select prompts by logical id.

Run `uv run pytest tests/unit -q` before you open a pull request.
