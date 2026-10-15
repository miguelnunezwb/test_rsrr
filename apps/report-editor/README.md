# Local report editor

Edit the latest Niger 2.1 and 2.2 drafts in the browser.

## Run

From this folder:

```text
npm install
npm run import:ne
npm run dev
```

Open http://127.0.0.1:5173. The server reads `OPENAI_API_KEY` from the repo root `.env`.

## Silver files

Import reads:

- `.local_data/silver/editing/NE_2_1_edit.json`
- `.local_data/silver/editing/NE_2_2_edit.json`
- matching coverage, citations, and tables files

If 2.2 is missing locally, export it from the Databricks workspace:

```text
databricks workspace export \
  "/Users/lauren.n.dahlin@gmail.com/.bundle/rsrs-parse-demo-databricks/dev/files/.local_data/silver/editing/NE_2_2_edit.json" \
  --file "../../.local_data/silver/editing/NE_2_2_edit.json" \
  --format AUTO
```

Repeat for coverage, citations, and tables.

## Tests

```text
npm test
```
