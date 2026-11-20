# Local report editor

Edit the latest Niger 3.1 and 3.2 drafts in the browser.

## Run

From this folder:

```text
npm install
npm run import:ne
npm run dev
```

Open http://127.0.0.1:5173. The server reads `OPENAI_API_KEY` from the repo root `.env`.

## Reporting files

Import reads `.local_data/gold_artifacts/reporting/latest.json`, then:

- `{run_id}/NE/3_1/edit.json`
- `{run_id}/NE/3_2/edit.json`
- matching coverage, citations, and tables files

If those files are missing locally, run Step 6 in `notebooks/00_orchestration/00_run_pipeline.ipynb` with `DOWNLOAD_SILVER = True`.

## Tests

```text
npm test
```
