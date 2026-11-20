# Text generation versions

This page lists versions that affect how report text is retrieved and written.
Under each heading, the current version comes first.

`section_id` is the report section. `step_number` is the writing step from the source folder. `yaml_format_version` is the YAML file format. Those three values do not have to match.

Prompt fingerprints are a hash of the rendered prompt. They are not a version number. Notebooks log them so a run can show which prompt text was used.

This page covers the writing pipeline only. LINK-KG NER prompts, ontology CSVs, and report-editor UI copies are out of scope.

## YAML format (`yaml_format_version`)

### `3.0-nov2026` (current)

Live specs use the key `yaml_format_version`. They require `step_number`. Report sections `3.1` and `3.2` replace `2.1` and `2.2`. Construction specs stay `4.1`, `4.2`, and `4.3`. Financial environment specs `5.1` and `5.2` are new.

### `2.2-draft`

Previous live value. Used the old key `spec_version`. School infrastructure specs were still `2.1` and `2.2`.

### `2.1-draft`

Older draft of the same key. Kept in retired YAML.

### `2.0-draft`

First v2 draft of the YAML shape. Kept in retired YAML.

### `1.0`

Oldest format in retired files.

## Section specifications

### Live files (current)

Live files match `section_id`:

- `3_1.yml` (`section_id` `3.1`, `step_number` 2)
- `3_2.yml` (`section_id` `3.2`, `step_number` 2)
- `4_1.yml` (`section_id` `4.1`, `step_number` 3)
- `4_2.yml` (`section_id` `4.2`, `step_number` 3)
- `4_3.yml` (`section_id` `4.3`, `step_number` 3)
- `5_1.yml` (`section_id` `5.1`, `step_number` 4)
- `5_2.yml` (`section_id` `5.2`, `step_number` 4)

The old `_v2` filename suffix is gone. The format id lives in `yaml_format_version`.

### Older files

Retired copies keep names such as `2_1_v2.yml` and the `spec_version` key.

## Reporting prompts

These ids come from `assets/prompts/registry.yml`.

### Extract (`facts_v003.md`)

Current extract prompt. It can use optional `graph_facts` hints. `facts_v002.md` extracted facts before those hints.

### Coverage (`assess_v001.md`)

Current coverage prompt. This is the first coverage file.

### Table (`create_v003.md`)

Current table prompt. It adds `official_name` and `rolled_up_from` rules. `create_v002.md` ran before those rules.

### Write (`write_v004.md`)

Current write prompt. It adds graph `official_name` and `parent_body` rules. `write_v003.md` ran before those rules.

### Edit (`edit_v002.md`)

Current edit prompt. `edit_v001.md` is the retired edit file.

## Shared writing components

Current shared files:

- `shared/scope_application_rules.md`
- `shared/narrative_rules.md`

Extract and write load these files through the prompt registry.

## Silver artifacts (`artifact_version`)

### `3.0-nov2026` (current)

JSON from notebooks 08 and 09 uses this stamp. It versions the JSON shape, not the YAML file.

Notebook 09 also stores `run_id`, `prompt_id`, `prompt_file`, and `prompt_fingerprint` on each stage JSON file. Citation and actor files store `run_id` only.

### Run records (`1.1`) (current)

Run records use `artifact_version: 1.1`. That stamp is a different object from the JSON shape stamp. Keep them separate.

A `1.1` record stores the full prompt text and the full section YAML. It also stores prompt ids, file paths, and fingerprints. The file lives at `gold_artifacts/reporting/{run_id}/{country}/{section}/run.json`.

It also stores a `knowledge_graph` object. That object copies the live mode from `assets/specifications/retrieval_and_generation.yml`. Allowed modes are `none`, `identity`, and `graph`. `identity` uses 06a and 06b for actor matching. `graph` also uses 06d edges for retrieval expansion. Notebook 08 stores the same object on the retrieval JSON.

### Run records (`1.0`)

Older run records used `artifact_version: 1.0` and stored prompt ids only, not the prompt text.

## Chunking methods

These names come from `setup.py`. They version how source text is split before retrieval.

### `page_window_v1` (current)

Splits parsed document pages into overlapping windows.

### `spreadsheet_sheet_v1` (current)

Keeps one spreadsheet sheet as one chunk.

## Vector index names

The index name is frozen at creation. A new column such as `step_number` needs a new index.

### `qwen3_0_6b_v3` (planned current)

Default retrieval index on `gold_retrieval_chunks`. The previous name was `qwen3_0_6b_v2`.

### `qwen3_0_6b_hier_v2` (planned current)

Optional second index on `gold_retrieval_chunks_hier`. The previous name was `qwen3_0_6b_hier_v1`.
