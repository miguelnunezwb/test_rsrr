# How to use the report editor

The report editor lets you review Niger sections 2.1 and 2.2 in a browser. You can type in the draft and edit tables. You can also ask for AI changes and save web research.

The app runs on your computer. Start it from `apps/report-editor/`. It reads Silver JSON files on this machine.

Edits stay in a local SQLite database. SQLite is a small database stored in one file. That file is `.local_data/report-editor/editor.sqlite`. Git ignores `.local_data/`.

Two browser tabs on this computer can edit the same report together. The collaboration data stays on this machine.

AI and web search are optional. If you set `OPENAI_API_KEY`, the server sends those requests to OpenAI. The page still opens when the key is missing. The AI buttons stay off.

## What you need

- Node.js 20 or newer, which includes npm
- Silver files for Niger sections 2.1 and 2.2
- An OpenAI API key in the repo root `.env` if you want AI or web search

The server also reads `apps/report-editor/.env` when that file exists. A sample is in `apps/report-editor/.env.example`. The repo root `.env` is enough for a local demo.

## Get the Silver files

Import expects these files under the repo root:

- `.local_data/silver/editing/NE_2_1_edit.json`
- `.local_data/silver/editing/NE_2_2_edit.json`
- `.local_data/silver/coverage/NE_2_1_coverage.json`
- `.local_data/silver/coverage/NE_2_2_coverage.json`
- `.local_data/silver/citations/NE_2_1_citation_registry.json`
- `.local_data/silver/citations/NE_2_2_citation_registry.json`
- `.local_data/silver/tables/NE_2_1_table.json`
- `.local_data/silver/tables/NE_2_2_table.json`

If a file is only in the Databricks workspace, export it into the matching local path. Replace `<workspace files folder>` with the bundle `files` folder for your user.

```text
databricks workspace export \
  "<workspace files folder>/.local_data/silver/editing/NE_2_2_edit.json" \
  --file ".local_data/silver/editing/NE_2_2_edit.json" \
  --format AUTO
```

Repeat that command for each missing coverage, citations, and tables file. Do the same for section 2.1 when those files are missing too.

## Start the app

From `apps/report-editor/`:

```text
npm install
npm run import:ne
npm run dev
```

Open http://127.0.0.1:5173.

`npm run import:ne` loads the Niger report into the local database. The dev server also imports on startup when that report is not there yet. The page talks to an API on port 8787. You only need to open port 5173.

Run `npm run import:ne` again only when you want a fresh copy of the Silver files. Import clears the live report, the chats, and the research notes. It also clears the collaboration text. Saved versions stay in the database.

## The screen

The top bar shows the report title and the section title. Use **Select a Section** to switch between 2.1 and 2.2.

Each subsection shows a heading and its question. Under that, each paragraph is a card. The line under the section menu says you can click the paragraph text to edit it.

**Save Version** and **Revert** in the top bar apply to the whole report. The same kinds of buttons on a card apply to that paragraph or table.

## Edit a paragraph

Click the paragraph and type. Citation markers stay as small chips inside the text.

A **Saved** line under the paragraph means the latest typing is stored in the local editor database. **Saving...** means that write is still finishing.

**Revert** on the card restores that paragraph to the imported draft. Confirm before it changes the text. If the paragraph has saved web research, you can also check **Also delete saved web research**.

**Revert** in the top bar restores every paragraph and every table to the imported draft. The same research checkbox appears when any saved research exists.

## Citations

Hover a citation chip to see its source. Click the chip to keep the card open. Click the close mark to dismiss it.

A source document chip shows a number. The card shows the document title, the source location, and a short excerpt. A web chip shows a W before the number. Its card links to the page.

## Coverage

Open **Show Coverage Report** on a paragraph. The report shows a label and a score for the paragraph, then one block per question.

Each question lists supported information, missing information, and suggested additional information. Supporting sources are clickable.

If you have edited the paragraph, the report says coverage was generated earlier. The score stays as it was when coverage ran.

## AI edits

**Add AI edits** opens a side panel. It stays disabled until `OPENAI_API_KEY` is set. The card tells you to set that key in the repo `.env`.

Type what you want changed, then press **Send**. The assistant replies in the panel. When it proposes a new paragraph, the panel shows **Proposed revision**.

Press **Apply** to put that text into the paragraph. Press **Discard** to leave the paragraph as it is. You can send another request in the same panel.

## Web research

**Add Web Research** opens the same side panel in research mode. Ask a question. The panel says it is searching the web, and that search can take a minute.

The reply lists web sources. You can then:

- **Add to paragraph.** Choose how the finding should go in. Add a short note if you want, then press **Draft the edit**. Apply or discard the proposal as you would for an AI edit.
- **Save as research.** Add your own notes, then press **Save**. The finding stays with the paragraph until you add it to the text.

Ways to add a finding:

- Add a sentence at the end
- Fold it into an existing sentence
- Rewrite the whole paragraph
- Something else

Saved notes appear under **Saved web research**. Each note is marked **Added to paragraph** or **Not in paragraph**. **Open in assistant** brings that finding back so you can add it later.

## Tables

A table sits under the paragraph it follows. Click a cell to edit it. **Delete** asks you to confirm before it removes that row.

**Add AI edits** on a table opens the side panel for that table. Apply and discard work the same way as for a paragraph. **Revert** restores the imported table.

## Versions

**Select a Version** lists saved copies of the report text. The first version is the imported run. Its name is a timestamp.

**Save Version** asks you to confirm, then stores the current paragraphs and tables. The new version name is a timestamp. It becomes the selected version.

If you pick another version while the text differs from the loaded one, the app asks whether to save. **Yes** stores the current text, then loads the other version. **No** loads the other version and drops the unsaved edits. Cancel stays on the current version.

## Tests

From `apps/report-editor/`:

```text
npm test
```
