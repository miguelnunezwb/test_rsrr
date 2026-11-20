# How to use the report editor

The report editor is a Databricks App. You sign in with your Databricks account. You review report drafts, edit paragraphs and tables, ask for AI changes, comment on text, and download Markdown.

The app reads live editor state from Lakebase. Lakebase is Databricks managed Postgres. Notebook 09 writes reporting JSON to the `gold_artifacts` volume. Notebook 09b copies that JSON into Lakebase. The app does not read the volume at runtime.

Each person edits their own copy. You can load another person's saved version. After you edit it, **Save Version** stores a new copy under your name.

## What you need

- Access to the `sirs-report-editor` app (`CAN USE`)
- A reporting run imported by `notebooks/70_publishing/09b_import_editor_lakebase.ipynb`

Until 09b runs, the app shows that this country does not have report text yet.

Restart the app before you re-run 09b after a schema change. The app creates new Lakebase columns on startup.

## The screen

The blue bar shows the report title on the left and a country menu. **Save Version**, **Revert**, and **Download Markdown** sit on the right. Those buttons apply to the whole report.

Use **Select Section** or the back and forward arrows to move between pages. The page title sits as a heading on the white area.

The country menu lists Benin, Guinea, Mali, and Niger. Guinea is the default. If a country has no imported report, the page says to run notebook 09, then notebook 09b.

The first page is **Sources**. It shows the sources used to generate the sections of the report. The "Matched sections" column reports which sections of the report used that document.

Documents are grouped by writing step: School Infrastructure Policy, Construction Environment, and Financial Environment. An empty match list means retrieval did not use that document. **Add Comment** under a table opens a comment box for that step.

A section page uses an `h2` such as `3.1 School Infrastructure Institutional Framework`. Each subsection shows a heading, its question, and paragraph cards.

## Edit a paragraph

Click the paragraph and type. Citation markers stay as small chips inside the text.

A **Saved** line under the paragraph means the latest typing is stored as your live draft. **Saving...** means that write is still finishing.

**Revert** on the card restores that paragraph to the loaded version.

## Citations

Hover a citation chip to see its source. Click the chip to keep the card open.

## Coverage

Open **Show Coverage Report** on a paragraph. The report shows a label and a score, then one block per question.

## Prompt spec

**Go to prompt template** sits under each paragraph and table, above the buttons. It opens a side panel with the YAML that generated that item.

**Original Prompt Spec** is the YAML from the reporting run. **Request edits to spec.** lets you edit a copy and add a comment. **Save** stores your name and a timestamp. It does not change the live report text.

**View requested edits or comments** lists the original spec and later requests.

Notebook 09b copies that YAML from `run.json` into Lakebase. If the YAML is missing, re-run 09b after the app has the new columns.

## AI edits

**Add AI edits** opens a side panel. It uses Databricks-hosted Claude Sonnet 5.5. Type what you want changed, then press **Send**. Press **Apply** to put a proposed paragraph into the editor.

## Web research

**Add Web Research** opens a message that the feature is not available until MAI models are added. Press **Okay** to close it. That button does not call a model.

## Comments

Select paragraph text to add a comment. The span turns yellow. The comment box appears under the selected text. Use the **X** to hide the box. A card in the right margin shows a short username, the comment, a reply box, and **Resolve**.

The username is the part of the sign-in email before `@`. The card does not show email, user id, or time.

**Show resolved comments** lists resolved threads so you can re-open them.

On the Sources page, **Add Comment** opens a box under that step table. The **X** hides it.

## Versions

**Select a Version** lists saved copies. Each row shows the version name, email, user id, and time. Pipeline imports have no owner email.

**Save Version** stores the current paragraphs and tables as your copy. It copies open comment threads onto the new version. Resolved threads stay on the old version.

If you pick another version while the text differs from the loaded one, the app asks whether to save first.

## Download Markdown

**Download Markdown** builds one `.md` file from the text on screen. Citations stay as editor markers such as `[^citation-001]`. Comments are not included. Gold Word files still come from notebook 11.

## Local development

From `apps/report-editor/`, set `DATABASE_URL` in `.env` and run `npm run dev`. Open http://127.0.0.1:5173. Set `DEV_USER_EMAIL` so your local user has a name.

## After notebook 09 JSON exists

Notebook 09b and the app types follow today's unit fixtures for `edit.json`, `sources.json`, coverage, citations, tables, and `run.json` section YAML. After a real reporting run lands under `gold_artifacts/reporting/{run_id}/`, compare those files to the fixtures. Update the 09b importer and the app types if the live JSON differs.

## Tests

From `apps/report-editor/`:

```text
npm test
```
