# RSRS Parse Demo for Databricks

This project parses legal and policy documents about school infrastructure. It chunks the text and retrieves relevant passages. It builds a document intelligence system for the Roadmap for Safer and Resilient Schools (RSRS).

The pipeline supports retrieval augmented generation (RAG). RAG finds source passages, then a language model writes from those passages. The pipeline also builds a LINK-KG knowledge graph and writes structured sections on institutional responsibilities. A knowledge graph stores facts as connected items.

## Architecture

Source files move through one pipeline.

1. Ingestion loads PDF, DOCX, and XLSX files, parses them, and stores metadata.
2. Chunking splits each document into short overlapping pieces.
3. LINK-KG extracts entities and relationships into a knowledge graph.
4. Retrieval searches a vector index, then can add linked graph facts.
5. Reporting writes the section from extracted facts, coverage scores, and a table.
6. Publishing turns the section into Markdown and a Word file.

The report editor is a Databricks App. It reads editor state from Lakebase after notebook 09b imports a reporting run. See [docs/parse_architecture.md](docs/parse_architecture.md) for the pipeline and [docs/report_editor.md](docs/report_editor.md) for the editor.

## Project structure

```text
rsrs-parse-demo-databricks/
├── setup.py                 # Databricks configuration bootstrap (%run ../../setup)
├── databricks.yml           # Asset Bundle targets
├── notebooks/               # Phase notebooks (primary entry points)
│   ├── 00_orchestration/    # Interactive runner (Jobs API sync + submit)
│   ├── 10_lakehouse/        # Setup and destructive wipe
│   ├── 20_ingestion/        # Load, parse, normalize, metadata
│   ├── 30_chunking/         # Chunk creation
│   ├── 40_linkkg/           # LINK-KG stages A through E (on the pipeline)
│   ├── 50_retrieval/        # Vector index prep and retrieval
│   ├── 60_reporting/        # Section generation
│   ├── 70_publishing/       # Editor Lakebase import, Markdown, DOCX, diagrams
│   └── 90_development/      # Environment checks
├── src/rsrs/                # Importable helpers (prompting, linkkg, path resolution)
├── apps/report-editor/      # Databricks report editor app
├── assets/                  # Prompts, specifications, templates, examples
│   └── prompts/registry.yml # Logical prompt ids to versioned files
├── schemas/ontology/        # Entity and relationship taxonomy CSVs
├── schemas/contracts/linkkg/# LINK-KG record contracts and unexecuted DDL
├── schemas/contracts/editor/# Editor Lakebase schema
├── docs/                    # Pipeline architecture and editor guide
├── tests/                   # Local unit tests
├── tools/                   # Evaluation CLI and archived patch scripts
├── !source_documents/       # Local source PDFs and DOCX by country (gitignored)
└── .local_data/             # Local generated artifacts (gitignored)
```

## Report editor

The editor lives in `apps/report-editor/`. Notebook 09b loads reporting JSON into Lakebase. The app reads that database.

You can type in paragraphs, edit tables, comment, and download Markdown. AI edits use Databricks Claude Sonnet 5.5.

How to deploy and use the screen: [docs/report_editor.md](docs/report_editor.md).

## Setup

Requires Python 3.12 and [uv](https://github.com/astral-sh/uv).

```bash
uv sync --group dev
```

The project targets **Databricks Runtime 17.3 LTS**. Code is intended to run both locally and on Databricks via the VS Code or Cursor Databricks extension.

Shared catalog, schema, and table names live in `setup.py`. Volume, chunking, and Vector Search settings live there too. Pipeline notebooks load them with `%run ../../setup`. The runner uploads `setup.py` as the workspace notebook `setup`.

### Databricks login

The notebooks run against the Azure Databricks workspace in `databricks.yml`. A profile is a named login stored on your computer. Each person creates their own profile. Do not copy another person's profile name into the repo.

1. Confirm you can open the work workspace in a browser:
   `https://adb-8552758251265347.7.azuredatabricks.net`
   Sign in with your work account.
2. Install the [Databricks CLI](https://docs.databricks.com/dev-tools/cli/install.html) if `databricks --version` fails.
3. Create a profile. Use any name of your own:

```bash
databricks auth login --host https://adb-8552758251265347.7.azuredatabricks.net --profile <your-name>
```

4. Finish sign-in in the browser. Use the same work account. Allow `all-apis` if asked.
5. Check the profile:

```bash
databricks auth profiles
```

The new profile should show that host and `Valid`.
6. Optional: make it the CLI default:

```bash
databricks auth switch --profile <your-name>
```

7. In the Databricks extension, set **Auth Type** to that profile.

Leave `DATABRICKS_PROFILE = None` in `00_orchestration/00_run_pipeline.ipynb`. The runner picks a profile whose host matches `databricks.yml`. Set a name there only when you must force one login.

If the browser says the account does not exist in tenant `Default Directory`, you picked the wrong Microsoft account. Sign out of extra accounts. Sign in again with the work account for this workspace.

## Notebook pipeline

Paths are relative to `notebooks/`. Orchestrate with `00_orchestration/00_run_pipeline.ipynb`.

| Notebook | Purpose |
|---|---|
| `00_orchestration/00_run_pipeline` | Sync sources and run notebooks as Jobs on a cluster |
| `10_lakehouse/01a_wipe_existing_tables` | Opt-in Delta table wipe. The default pipeline skips it. |
| `10_lakehouse/01b_setup_lakehouse` | Create catalog, schema, volumes, tables |
| `20_ingestion/02_load_local_documents` | Sync local files to the volume |
| `20_ingestion/03_ingest_and_parse` | Parse PDFs and DOCX with `ai_parse_document` |
| `20_ingestion/04a_process_text` | Clean page text into `silver_document_pages` |
| `20_ingestion/04b_process_spreadsheets` | Normalize .xlsx into `silver_spreadsheet_sheets` |
| `20_ingestion/05_process_docs` | LLM metadata extraction into `silver_documents` |
| `30_chunking/06_create_chunks` | Chunk text with provenance |
| `40_linkkg/06a_extract_entity_mentions` | Extract entity mentions from every chunked document |
| `40_linkkg/06b_map_entities` | Map mentions to entities for every chunked document |
| `40_linkkg/06c_resolve_entity_references` | Resolve entity references in chunk text |
| `40_linkkg/06d_build_knowledge_graph` | Build gold graph rows for every chunked document |
| `40_linkkg/06e_visualize_knowledge_graph` | Save one HTML graph per document |
| `50_retrieval/07_prepare_retrieval_chunks` | Embed chunks; build and sync the vector index |
| `50_retrieval/08_retrieve` | Section retrieval into local Silver JSON, with optional graph expansion |
| `60_reporting/09_generate_sections` | Extract, then coverage, table, write, and edit |
| `70_publishing/09b_import_editor_lakebase` | Copy reporting JSON into Lakebase |
| `70_publishing/10_assemble_markdown` | Gold Markdown with notes |
| `70_publishing/11_convert_to_doc` | Markdown to DOCX |
| `70_publishing/12_create_document` | Assemble the full report document |
| `70_publishing/13_create_diagrams` | Institutional diagrams |

Prompts are selected by logical id from `assets/prompts/registry.yml`. Active ids point at the current prompt files. Retired files stay under `assets/prompts/retired/`.

## Multi-country support

Source documents are organised by **ISO 3166-1 alpha-2 country code**. Examples are `BJ` for Benin, `ML` for Mali, and `NE` for Niger.

The country mapping lives in `!source_documents/countries.csv`. To add a new country, add a row to that CSV and create a matching subfolder. The pipeline detects it on the next run of `02_load_local_documents`.

## Edit and iterate on prompts

Pick countries, sections, and the reporting model in `assets/specifications/retrieval_and_generation.yml`. Notebooks 08 through 11 read that file. Do not change country or section lists inside those notebooks.

The file also sets `knowledge_graph.mode`. Keep `none` when you only want vector search. `none` is currently recommended due to the long processing time for the knowledge graph.

Section questions live in `assets/specifications/sections/`. The prompt text lives in Markdown files under `assets/prompts/`. `assets/prompts/registry.yml` is a list that tells each notebook which of those files to use. If you write a new prompt file, find the matching name in the registry. Change its `file` line to the new filename. After any of those edits, run retrieval and reporting again.

### Notebooks to run

Run these three notebooks in order:

1. `50_retrieval/08_retrieve` finds passages for each section.
2. `60_reporting/09_generate_sections` extracts facts and writes the text.
3. `70_publishing/09b_import_editor_lakebase` copies the run into Lakebase.

You can run them one by one, or start them from the orchestration notebook.

### Run the notebooks by hand

Open each notebook in that order. Attach it to cluster `KIUSD-WA-SIRS-CLUSTER`. Do not pick Serverless. Run all cells. Wait until one notebook finishes before you start the next.

### Run them from the orchestration notebook

Open `notebooks/00_orchestration/00_run_pipeline.ipynb`.

Attach this notebook to the cluster. Do not use Serverless.

In Cursor or VS Code, use the Databricks compute picker at the top of the notebook. Pick `KIUSD-WA-SIRS-CLUSTER`. In the Databricks workspace, use the cluster dropdown. Pick the same cluster.

The runner then submits one job for each notebook. Those jobs also need the cluster.

In Step 1, confirm these settings:

- `RUN_NOTEBOOKS` lists `08_retrieve`, `09_generate_sections`, and `09b_import_editor_lakebase`. That list is the default.
- `CLUSTER_ID` is the cluster id, not `None`. `None` sends the jobs to serverless compute.
- `SYNC_BEFORE_RUN` is `True`, so your YAML and prompt edits upload first.

Run the cells from top to bottom. The notebook prints a summary when the jobs finish.
