# RSRS Parse Demo — Databricks

A Databricks-based demo for parsing, chunking, retrieving, and analyzing legal and policy documents related to school infrastructure. This creates a document intelligence system for the **Roadmap for Safer and Resilient Schools (RSRS)**.

The project supports RAG workflows, LINK-KG entity stages on the pipeline, and structured analysis of institutional responsibilities for school infrastructure.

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
│   ├── 70_publishing/       # Markdown, DOCX, diagrams
│   └── 90_development/      # Environment checks
├── src/rsrs/                # Importable helpers (prompting, linkkg, path resolution)
├── assets/                  # Prompts, specifications, templates, examples
│   └── prompts/registry.yml # Logical prompt ids → versioned files
├── schemas/ontology/        # Entity and relationship taxonomy CSVs
├── schemas/contracts/linkkg/# LINK-KG record contracts + unexecuted DDL
├── resources/               # Future Databricks job YAML only
├── tests/                   # Local unit tests
├── tools/                   # Evaluation CLI and archived patch scripts
├── !source_documents/       # Local source PDFs/DOCX by country (not committed)
└── .local_data/             # Local generated artifacts (not committed)
```

## Setup

Requires Python 3.12 and [uv](https://github.com/astral-sh/uv).

```bash
uv sync --group dev
```

The project targets **Databricks Runtime 17.3 LTS**. Code is intended to run both locally and on Databricks via the VS Code extension.

Shared catalog, schema, table, volume, chunking, and Vector Search constants live in `setup.py`. Pipeline notebooks load them with `%run ../../setup` (the runner uploads `setup.py` as the workspace notebook `setup`).

## Notebook pipeline

Paths are relative to `notebooks/`. Orchestrate with `00_orchestration/00_run_pipeline.ipynb`.

| Notebook | Purpose |
|---|---|
| `00_orchestration/00_run_pipeline` | Sync sources and run notebooks via Jobs API serverless |
| `10_lakehouse/01a_wipe_existing_tables` | Drop Delta tables (opt-in; not in default pipeline) |
| `10_lakehouse/01b_setup_lakehouse` | Create catalog, schema, volumes, tables |
| `20_ingestion/02_load_local_documents` | Sync local ↔ volume; maintain manifest |
| `20_ingestion/03_ingest_and_parse` | Parse PDFs/DOCX with `ai_parse_document` |
| `20_ingestion/04a_process_text` | Clean page text → `silver_document_pages` |
| `20_ingestion/04b_process_spreadsheets` | Normalize .xlsx → `silver_spreadsheet_sheets` |
| `20_ingestion/05_process_docs` | LLM metadata extraction → `silver_documents` |
| `30_chunking/06_create_chunks` | Chunk text with provenance |
| `40_linkkg/06a_extract_entity_mentions` | Extract entity mentions from every chunked document |
| `40_linkkg/06b_map_entities` | Map mentions to entities for every chunked document |
| `40_linkkg/06c_resolve_entity_references` | Resolve entity references in chunk text |
| `40_linkkg/06d_build_knowledge_graph` | Build gold graph rows for every chunked document |
| `40_linkkg/06e_visualize_knowledge_graph` | Save one HTML graph per document |
| `50_retrieval/07_prepare_retrieval_chunks` | Embed chunks; build/sync vector index |
| `50_retrieval/08_retrieve` | Section retrieval → local Silver JSON (optional graph expansion) |
| `60_reporting/09_generate_sections` | Extract → actors → coverage → table → write → edit |
| `70_publishing/10_assemble_markdown` | Gold Markdown with notes |
| `70_publishing/11_convert_to_doc` | Markdown → DOCX |
| `70_publishing/12_create_document` | Assemble full report document |
| `70_publishing/13_create_diagrams` | Institutional diagrams |

Prompts are selected by logical id from `assets/prompts/registry.yml`. Do not hard-code prompt paths or auto-load from `assets/prompts/retired/`.

## Multi-country support

Source documents are organised by **ISO 3166-1 alpha-2 country code** (e.g. `BF` for Burkina Faso, `ML` for Mali). The country mapping lives in `!source_documents/countries.csv`. To add a new country, add a row to that CSV and create a matching subfolder — the pipeline will detect it automatically on the next run of `02_load_local_documents`.

## Local tests

```bash
uv run pytest tests/unit -q
```

## Reference material

A local LINK-KG research snapshot may live under `reference/third_party/linkkg/` (gitignored). See [docs/third_party_linkkg.md](docs/third_party_linkkg.md). Do not import it from production code.

RSRS LINK-KG lives under `src/rsrs/linkkg/`, `notebooks/40_linkkg/`, and `assets/prompts/linkkg/` (experimental registry ids). Notebooks `06a` through `06e` run on the pipeline after chunking and before retrieval. See [docs/linkkg_stages.md](docs/linkkg_stages.md).

After vector search, notebook `08_retrieve` can walk `gold_kg_*` from seed chunk IDs and attach linked chunks plus graph fact lines to the retrieval JSON. Notebook `09` can pass those facts into extract as hints. See [docs/graph_retrieval_expansion.md](docs/graph_retrieval_expansion.md).
