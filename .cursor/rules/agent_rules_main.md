## Project context

This project is a Databricks-based demo for parsing, chunking, retrieving, and analyzing legal and policy documents related to school infrastructure.

The project uses the Roadmap for Safer and Resilient Schools (RSRS) as a core example document. The broader goal is to support RAG, knowledge graph extraction, and structured analysis of legal/institutional responsibilities for school infrastructure.

## Project structure

Use this layout:

- `notebooks/`: phase entry points. The notebook is the primary runnable artifact. Grouped as `00_orchestration/`, `10_lakehouse/`, `20_ingestion/`, `30_chunking/`, `40_linkkg/`, `50_retrieval/`, `60_reporting/`, `70_publishing/`, `90_development/`.
- `notebooks/scratch/`: temporary `.py` scripts used to develop and debug notebook code. Gitignored. Remove them after migration. Never import or `%run` them from a notebook.
- `notebooks/example_code/`: ignored Databricks example notebooks for reference only. Do not import or depend on them.
- `notebooks/40_linkkg/`: LINK-KG Stages A–C, graph construction, and read-only visualization (06a–06e). Step 1 authors modules under `src/rsrs/linkkg/`, prompts, contracts, and notebook callers. Do not add these notebooks to `PIPELINE_NOTEBOOKS`, run them, call models, or write Delta until Step 2 is explicitly authorized.
- `src/rsrs/`: importable Python modules for reusable logic. Notebooks put `src/` on `sys.path` and import. Add a module when logic is reused or needs a test; do not create empty packages for future stages.
- `assets/`: source-controlled prompts, shared components, section specifications, templates, and examples. Runtime code loads these; it must not edit them.
- `assets/prompts/registry.yml`: logical prompt ids → versioned files. Notebooks select prompts by id. Never hard-code prompt paths or auto-scan `assets/prompts/retired/` or archive directories.
- `assets/prompts/linkkg/`: LINK-KG prompt families (stage, shared, locales, project). Register logical ids as `experimental` in `registry.yml`.
- `schemas/ontology/`: authoritative entity and relationship taxonomy CSVs. The v2 entity file is the only active taxonomy; older files live under `schemas/archive/`.
- `schemas/contracts/linkkg/`: machine-readable LINK-KG record contracts and unexecuted DDL for stage tables / deferred gold column extensions.
- `setup.py`: shared Databricks configuration bootstrap (catalog, schema, tables, volumes, chunking, Vector Search). Uploaded as workspace notebook `setup` and loaded with `%run ../../setup`. Do not treat it as a second importable config module.
- `tests/`: local unit tests for code in `src/rsrs/`.
- `tools/`: maintained evaluation CLI under `tools/evaluation/`; one-off historical patchers under `tools/archive/`.
- `!source_documents/`: local source document staging by country code (contents mostly gitignored).
- `.local_data/`: local generated artifacts. Never commit this folder.
- `databricks.yml`: Databricks Asset Bundle configuration.
- `pyproject.toml` / `uv.lock`: Python and uv dependency configuration.
- `README.md`: project overview and setup notes.
- `docs/`: documentation for an external audience. Tracked. Use it for durable explanations an outside reader should see. See `.cursor/rules/docs-and-notes.mdc`.
- `notes/`: handoff notes, planning, and other working write-ups. Gitignored. Do not put these in `docs/`, and do not link to `notes/` from the README or from `docs/`.

## Development environment

- Use Python 3.12.
- Manage the local virtual environment with `uv` (`uv sync --group dev` for pytest).
- Prefer code that works both locally and when run on Databricks through the VS Code extension.
- Avoid hard-coded local paths. Use `rsrs.platform.runtime.find_repo_root()` and related helpers, or walk parents for `setup.py`.
- Never assume `.local_data/` exists in Databricks.

## Coding style

- Write clear, modular Python.
- Prefer small functions with explicit inputs and outputs.
- Use type hints for public functions.
- Add docstrings for non-trivial functions.
- Avoid unnecessary abstractions.
- Do not add production complexity unless it helps the demo.
- Keep code readable for someone learning Databricks, RAG, and document processing.

## Editing and creating notebooks

When working on a Jupyter notebook, develop and debug the code in a temporary `.py` script first. This reduces notebook tool calls.

- Put the temporary script in `notebooks/scratch/`.
- Once the code works, migrate the analysis-oriented code into logical notebook cells.
- Keep long, reusable, or self-contained functions in `.py` modules under `src/rsrs/` and import them into the notebook.
- The notebook remains the primary final artifact: configure, call modules, write outputs, and display QA.
- Remove the temporary script after migration. Do not keep it as a second source of truth, and do not reference it from the notebook.

## Notebook style

Notebooks should:

- Be organized as step-by-step demos under the correct phase directory.
- Use markdown cells to explain the purpose of each section.
- Give each step and substep a header that names what the code does. Under the header, say what the work accomplishes. Then name the inputs, outputs, and any helper, and say what those inputs and outputs hold. See `.cursor/rules/step-explanations.mdc`.
- Keep analysis cells minimal and readable, and call long or reusable functions from `src/rsrs/`.
- Avoid embedding large prompts in notebook cells. Load prompts through `rsrs.prompting` and the registry.
- Load shared Databricks defaults with `%run ../../setup` (one level up from the phase directory to the repo root workspace notebook `setup`).
- Make it easy to run one notebook at a time.
- Place cell boundaries deliberately. Where a notebook builds interactive widgets, put widget construction in its own cell so re-running an earlier section does not tear down and rebuild the UI.

## Databricks conventions

- Use Unity Catalog Volumes for project documents once running in Databricks.
- Use Delta tables for parsed, cleaned, chunked, and indexed outputs.
- Use Databricks Vector Search for retrieval workflows.
- Use MLflow tracing when building or testing agentic workflows.
- Prefer Databricks-native APIs when they simplify deployment, governance, or observability.
- Keep Databricks workspace paths, catalog names, schema names, volume names, and endpoints configurable via `setup.py` and notebook parameters.
- Preserve the existing vector endpoint, index, and embedding model constants in `setup.py` unless evaluation supports a deliberate change.

## Pipeline job runs

The runner submits one notebook at a time with `jobs.submit`. Before a new submit, list active runs for that notebook. Cancel any run that is pending, running, terminating, or waiting to retry. If a run fails because of a code error, cancel the remote run before editing and submitting again. Do not start a second runner while a job for the same notebook is still going.

## RAG and document-processing conventions

The core workflow follows this order:

0. Lakehouse setup (`10_lakehouse/01b_setup_lakehouse`); optional wipe is separate and opt-in.
1. Ingest documents from a Unity Catalog Volume (`20_ingestion/02`–`03`).
2. Parse and normalize content (`20_ingestion/04a`–`04b`).
3. Extract document metadata (`20_ingestion/05_process_docs`).
4. Chunk content with source metadata (`30_chunking/06_create_chunks`).
5. LINK-KG entity stages after chunking (`40_linkkg/06a`–`06e`): authored under Step 1 of the methodology plan; not on the automatic pipeline until Step 2 gates pass. `06e` is read-only visualization.
6. Prepare retrieval chunks and sync the vector index (`50_retrieval/07_prepare_retrieval_chunks`).
7. Retrieve evidence for section specs (`50_retrieval/08_retrieve`).
8. Generate section artifacts (`60_reporting/09_generate_sections`).
9. Publish Markdown, DOCX, documents, and diagrams (`70_publishing/10`–`13`).

All chunks should preserve useful provenance metadata, such as:

- source file path
- document name
- page number, if available
- chunk ID
- section or heading, if available
- extraction method, if relevant

## Knowledge graph conventions (LINK-KG Step 1)

- Implement under `src/rsrs/linkkg/` and `notebooks/40_linkkg/`, with prompts under `assets/prompts/linkkg/`.
- Step 1 is code-only: author prompts, contracts, modules, notebooks, and unexecuted tests. Do not run pytest, notebooks, model calls, Spark, or Databricks jobs for LINK-KG until Step 2 is authorized.
- Do not add `40_linkkg/*` to `PIPELINE_NOTEBOOKS`. Do not change notebook 09, retrieval, or live lakehouse `CREATE TABLE` statements during Step 1.
- Preserve the link between extracted entities, relationships, and source chunks. Never overwrite `silver_docs_chunked.chunk_text`.
- Prefer high-recall mention detection, then mapping and resolution. Use ontology CSV processing modes (identity / controlled / hybrid; exclude categories 10 and 12 from canonical entities).
- Keep schemas under `schemas/ontology/` and contracts under `schemas/contracts/linkkg/`.
- Prefer structured outputs from LLMs; validate spans, ontology membership, and Stage C fidelity in application code.
- Do not import `reference/third_party/linkkg/` into production code. Do not add GraphRAG, Nomic, Node2Vec, or UMAP.
- Prompts must be region-neutral; French/RSRS specifics live in locale components and project config, not stage prompt bodies or Python defaults.

## Prompts and assets

- Select prompts by logical id from `assets/prompts/registry.yml`.
- Shared instruction fragments live under `assets/prompts/shared/`.
- Section YAML lives under `assets/specifications/sections/`.
- Countries, sections, and knowledge graph mode live in `assets/specifications/retrieval_and_generation.yml`. Notebooks 08 through 11 load that file. Do not hard-code those lists or graph expansion flags in the notebooks.
- Retired prompts and draft specs stay under `retired/` directories and are not auto-loaded.
- Record prompt fingerprints for runs when the notebook already does so.

## Testing

- Add tests for reusable code in `src/rsrs/`.
- Prefer small unit tests over large integration tests.
- Use sample text fixtures rather than large PDFs.
- Do not require Databricks access for basic unit tests unless explicitly testing integration behavior.
- Run `uv run pytest tests/unit -q`.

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
- Put handoff notes, plans, and other working write-ups in `notes/`. Reserve `docs/` for documentation an external audience should read. Keep `notes/` gitignored. See `.cursor/rules/docs-and-notes.mdc`.

## When generating code

Before writing code, consider:

- Is this analysis-oriented notebook code, or a long, reusable, or self-contained function that belongs in a `.py` module under `src/rsrs/`?
- Has this been developed and debugged in a temporary `.py` script before notebook cells are edited?
- Does this need to run locally, on Databricks, or both?
- Are paths and Databricks resources configurable?
- Are prompts loaded by registry id rather than hard-coded paths?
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
- Develop and debug new logic in a temporary `.py` script, then migrate analysis-oriented code into a notebook
- Keep long, reusable, or self-contained functions in `src/rsrs/` and import them into the notebook

Do not import or depend directly on files in `notebooks/example_code/`.
