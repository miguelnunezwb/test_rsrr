# RSRS Parse Demo — Databricks

A Databricks-based demo for parsing, chunking, retrieving, and analyzing legal and policy documents related to school infrastructure. This creates a document intelligence system for the **Roadmap for Safer and Resilient Schools (RSRS)**.

The project supports RAG workflows, knowledge graph extraction, and structured analysis of institutional responsibilities for school infrastructure.

## Project structure

- `notebooks/` — pipeline notebooks (run in order; `scratch/` is gitignored authoring scaffolding)
- `!source_documents/` — local source PDFs/DOCX, organised by country code subfolder (not committed)
  - `countries.csv` — country code to name mapping (committed)
  - `manifest.csv` — document sync manifest, auto-generated (committed)
  - `BF/`, `GN/`, `ML/`, `NE/`, … — one folder per ISO 3166-1 alpha-2 country code
- `.local_data/` — locally generated artifacts (not committed)

## Setup

Requires Python 3.12 and [uv](https://github.com/astral-sh/uv).

```bash
uv sync
```

The project targets **Databricks Runtime 17.3 LTS**. Code is intended to run both locally and on Databricks via the VS Code extension.

## Notebook pipeline

| Notebook | Purpose |
|---|---|
| `00_run_pipeline` | Orchestrate notebooks via Jobs API serverless (default: 05→06→07) |
| `01a_wipe_existing_tables` | Drop Delta tables (run before rebuild) |
| `01b_setup_lakehouse` | Create catalog, schema, volumes, tables |
| `02_load_local_documents` | Sync local ↔ volume; maintain manifest |
| `03_ingest_and_parse` | Parse PDFs/DOCX with `ai_parse_document` |
| `04a_process_text` | Clean page text → `silver_document_pages` |
| `04b_process_spreadsheets` | Normalize .xlsx workbooks → `silver_spreadsheet_sheets` |
| `05_process_docs` | LLM metadata extraction → `silver_documents` |
| `06_create_chunks` | *(planned)* Chunk text with provenance |
| `07_prepare_retrieval_chunks` | *(planned)* Embed chunks; build vector index |
| `08a_evidence_extract` | Evidence extraction from retrieved chunks |
| `08aa_assess_evidence_coverage` | *(planned)* Coverage check before writing |
| `08b_write_text` | Draft Section 1 from evidence JSON |
| `08c_edit_text` | Edit drafted sections |
| `08d_convert_to_doc` | Export Markdown → Word documents |
| `09_create_document` | Assemble full report document |
| `10_create_diagrams` | Generate institutional diagrams |

## Multi-country support

Source documents are organised by **ISO 3166-1 alpha-2 country code** (e.g. `BF` for Burkina Faso, `ML` for Mali). The country mapping lives in `!source_documents/countries.csv`. To add a new country, add a row to that CSV and create a matching subfolder — the pipeline will detect it automatically on the next run of `02_load_local_documents`.
