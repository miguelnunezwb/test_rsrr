# RSRS Parse Demo — Databricks

A Databricks-based demo for parsing, chunking, retrieving, and analyzing legal and policy documents related to school infrastructure. This creates a document intelligence system for the **Roadmap for Safer and Resilient Schools (RSRS)**.

The project supports RAG workflows, knowledge graph extraction, and structured analysis of institutional responsibilities for school infrastructure.

## Project structure

- `notebooks/` — exploratory and demo notebooks (primary development happens here)
- `src/rsrs_parse_demo_databricks/` — reusable Python package code (promoted from notebooks)
- `tests/` — unit tests for `src/` code
- `resources/` — Databricks job, workflow, and bundle resources
- `.local_data/` — local PDFs and test files (not committed)

## Setup

Requires Python 3.12 and [uv](https://github.com/astral-sh/uv).

```bash
uv sync
```

The project targets **Databricks Runtime 17.3 LTS**. Code is intended to run both locally and on Databricks via the VS Code extension.

## Workflow overview

1. Ingest documents from a local folder or Unity Catalog Volume
2. Parse documents into structured content
3. Clean, normalize, and chunk content with provenance metadata
4. Store chunks in Delta tables
5. Build or update a Databricks Vector Search index
6. Test retrieval quality
7. Add RAG or agent behavior
8. Evaluate outputs and inspect traces with MLflow
