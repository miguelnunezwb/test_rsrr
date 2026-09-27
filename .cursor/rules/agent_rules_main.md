## Project context

This project is a Databricks-based demo for parsing, chunking, retrieving, and analyzing legal and policy documents related to school infrastructure.

The project uses the Roadmap for Safer and Resilient Schools (RSRS) as a core example document. The broader goal is to support RAG, knowledge graph extraction, and structured analysis of legal/institutional responsibilities for school infrastructure.

## Project structure

Use the existing structure:

- `.local_data/`: local PDFs, test files, downloaded samples. Never commit this folder.
- `notebooks/`: exploratory and demo notebooks. Notebooks orchestrate workflows and are the primary place for initial development.
- `notebooks/scratch/`: throwaway `.py` scaffolding used to author new notebooks. Gitignored. Never referenced by a notebook at runtime.
- `src/`: reusable Python package code (only after notebook validation).
- `tests/`: unit tests for code in `src/`.
- `resources/`: Databricks job, workflow, and bundle resources.
- `databricks.yml`: Databricks Asset Bundle configuration.
- `pyproject.toml`: Python and uv dependency configuration.
- `uv.lock`: locked dependencies.
- `README.md`: project overview and setup notes.

## Development environment

- Use Python 3.12.
- Manage the local virtual environment with `uv`.
- Prefer code that works both locally and when run on Databricks through the VS Code extension.
- Avoid hard-coded local paths. Use configuration variables or clearly named constants.
- Never assume `.local_data/` exists in Databricks.

## Coding style

- Write clear, modular Python.
- Prefer small functions with explicit inputs and outputs.
- Use type hints for public functions.
- Add docstrings for non-trivial functions.
- Avoid unnecessary abstractions.
- Do not add production complexity unless it helps the demo.
- Keep code readable for someone learning Databricks, RAG, and document processing.

## Notebook-first development

Use a notebook-first workflow.

- Prototype and test all new logic in `notebooks/` first.
- Do not write new reusable code directly in `src/` before testing it in a notebook.
- Once notebook code works and has a clear reusable purpose, refactor it into `src/`.
- After refactoring, update the notebook to call the new function or class from `src/`.
- Keep notebook cells clear and readable so they show how the logic was developed and validated.

## Notebook style

Notebooks should:

- Be organized as step-by-step demos.
- Use markdown cells to explain the purpose of each section.
- Prototype and validate workflow logic before it is moved into `src/`.
- Call reusable functions from `src/` only after the logic has already been tested in a notebook.
- Keep exploratory code minimal and readable.
- Avoid embedding large prompts, parsing logic, or transformation logic directly in notebook cells once it has been validated and moved to `src/`.
- Make it easy to run one notebook at a time.

## Authoring new notebooks

Draft a new notebook as a Databricks source-format `.py` file in `notebooks/scratch/`, then convert it to `.ipynb` in `notebooks/`. Do not build a new notebook cell by cell. Writing the whole file in one pass is faster, keeps imports and helper functions consistent, and lets the draft be syntax-checked and linted before it touches a cluster.

Source format:

- `# Databricks notebook source` as line 1.
- `# COMMAND ----------` on its own line between cells.
- `# MAGIC %md` followed by `# MAGIC ` prefixed lines for markdown cells.

Convert with `nbformat`: split on `# COMMAND ----------`, strip the `# MAGIC ` prefix to recover markdown cells, write the `.ipynb`.

The delivered `.ipynb` must stand alone:

- No import of, `%run` of, or any other reference to anything under `notebooks/scratch/`.
- No `sys.path` manipulation pointing at the scratch folder.
- Every helper function, constant, and config value the notebook uses is defined inside the notebook itself.
- After conversion, grep the `.ipynb` for `scratch` and confirm no path references, and confirm no cell uses a name that no earlier cell defines.

The scratch `.py` is stale the moment the `.ipynb` is run. It is scaffolding, not a mirror.

- Do not update it to track later notebook edits.
- Do not treat it as a source of truth in any follow-up task.
- Edit the `.ipynb` directly for later changes; targeted cell edits are appropriate once the notebook exists.
- `notebooks/scratch/` is gitignored so stale drafts are never committed.

Place cell boundaries deliberately. Where a notebook builds interactive widgets, the widget construction belongs in its own cell so re-running an earlier section does not tear down and rebuild the UI.

## Databricks conventions

- Use Unity Catalog Volumes for project documents once running in Databricks.
- Use Delta tables for parsed, cleaned, chunked, and indexed outputs.
- Use Databricks Vector Search for retrieval workflows.
- Use MLflow tracing when building or testing agentic workflows.
- Prefer Databricks-native APIs when they simplify deployment, governance, or observability.
- Keep Databricks workspace paths, catalog names, schema names, volume names, and endpoints configurable.

## RAG and document-processing conventions

The core workflow should generally follow this order:

0. Set up lakehouse (volumes, tables).
1. Ingest documents from a Unity Catalog Volume.
2. Parse documents into structured content.
3. Clean and normalize parsed content.
4. Chunk content with source metadata.
5. Store chunks in Delta.
6. Build or update a vector search index.
7. Test retrieval quality.
8. Add RAG or agent behavior.
9. Evaluate outputs and inspect traces.

All chunks should preserve useful provenance metadata, such as:

- source file path
- document name
- page number, if available
- chunk ID
- section or heading, if available
- extraction method, if relevant

## Knowledge graph conventions

When adding knowledge graph functionality:

- Preserve the link between extracted entities, relationships, and source chunks.
- Do not extract unsupported relationships.
- Favor high-recall extraction for institutions and actors, then classify entities in a later step.
- Keep schemas explicit.
- Store intermediate extraction outputs so they can be inspected and evaluated.
- Prefer structured outputs from LLMs when generating entities, relationships, or graph-ready records.

## Testing

- Add tests for reusable code in `src/`.
- Prefer small unit tests over large integration tests.
- Use sample text fixtures rather than large PDFs.
- Do not require Databricks access for basic unit tests unless explicitly testing integration behavior.

## Data and secrets

- Never commit `.local_data/`.
- Never commit secrets, tokens, workspace URLs, personal access tokens, or credentials.
- Do not hard-code private workspace identifiers unless they are placeholders.
- Use environment variables, Databricks secrets, or bundle variables for sensitive configuration.

## Writing and documentation

- Keep comments concise and useful.
- Explain why something is done when the reason is not obvious.
- Use plain language in markdown and README text.
- Avoid over-engineering the demo.
- Prefer practical, working examples over generic architecture descriptions.

## When generating code

Before writing code, consider:

- Should this live in a notebook or in `src/`?
- Has this logic already been tested in a notebook?
- Does this need to run locally, on Databricks, or both?
- Are paths and Databricks resources configurable?
- Is provenance preserved?
- Is the output inspectable?
- Could this be tested with a small fixture?

When uncertain, choose the simpler structure that keeps the project easy to understand and extend.

## Notebook Markdown Structure

- Use **one H1 (`#`) title** at the top describing the notebook purpose.

- Use **H2 (`##`) for major steps**, numbered sequentially:
  - Format: `## Step X: Description`

- Use **H3 (`###`) for sub-steps**, numbered as step.substep:
  - Format: `### X.Y Description`

Example:
# Parse and Chunk RSRS Document

## Step 1: Load Source Documents
### 1.1 Define input path
### 1.2 Load PDF files

## Step 2: Parse Content
### 2.1 Extract text
### 2.2 Inspect output

## Example Code (Reference Only)

The `notebooks/example_code/` directory contains example notebooks and code for RAG and GenAI workflows in Databricks.

- This code is **for reference only** and is **not part of the core project**.
- Do not treat this code as production-ready or directly integrated with the project.
- Use these examples to:
  - understand patterns and APIs
  - explore Databricks features (e.g., Vector Search, agents, MLflow tracing)
  - inform implementation decisions

When using ideas from this directory:

- Adapt them to fit the project structure and conventions
- Re-implement logic in project notebooks first (notebook-first workflow)
- Move reusable logic to `src/` only after validation

Do not import or depend directly on files in `notebooks/example_code/`.