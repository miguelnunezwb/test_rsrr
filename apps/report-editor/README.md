# Report editor

This app edits school infrastructure report drafts in a browser. On Databricks it runs as the `sirs-report-editor` app. Users sign in with their Databricks account.

## Databricks

The app reads editor state from Lakebase (managed Postgres). Notebook 09 writes reporting JSON to `gold_artifacts`. Notebook 09b copies that JSON into Lakebase. The app does not read the volume.

Attach these resources on the existing app, then deploy this folder:

- Lakebase project `sirs-report-editor`, branch `production`, database `databricks_postgres`
- Model `databricks-claude-sonnet-5-5` with Can query

Grant `CAN USE` to a workspace group such as `KIUSD-GFDRR-ADB-PRD-DEVELOPER`. Keep `CAN MANAGE` with people who deploy. Do not grant the whole `users` group.

```text
npm run prepare:databricks
cp -R .deploy /tmp/sirs-report-editor-deploy
databricks sync --full /tmp/sirs-report-editor-deploy /Users/ldahlin@worldbank.org/sirs-report-editor
databricks apps deploy sirs-report-editor --source-code-path /Workspace/Users/ldahlin@worldbank.org/sirs-report-editor
```

`prepare:databricks` builds the Vite client and a single Node server file. Copy `.deploy` to `/tmp` before sync. Git ignores `.deploy`, so a direct sync from that folder can skip files. The workspace app compute cannot reach npm, so the deploy folder has no runtime package install.

## Local

You need Node.js 20 or newer and a Postgres database.

```text
cp .env.example .env
# set DATABASE_URL
npm install
npm run dev
```

Open http://127.0.0.1:5173. Set `DEV_USER_EMAIL` in `.env` so versions and comments have an author.

Until notebook 09b imports a run, the page says no report is imported yet.

After notebook 09 writes real gold JSON, compare it to the unit fixtures. Update 09b and the app types if the files differ.

## Tests

```text
npm test
```
