import fs from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { EDITOR_DIR, SQLITE_PATH } from "./paths.ts";

fs.mkdirSync(EDITOR_DIR, { recursive: true });

export const db = new DatabaseSync(SQLITE_PATH);
db.exec("PRAGMA journal_mode = WAL");
db.exec("PRAGMA foreign_keys = ON");

db.exec(`
CREATE TABLE IF NOT EXISTS reports (
  id TEXT PRIMARY KEY,
  country_code TEXT NOT NULL,
  title TEXT NOT NULL,
  spec_version TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sections (
  id TEXT PRIMARY KEY,
  report_id TEXT NOT NULL,
  section_id TEXT NOT NULL,
  title TEXT NOT NULL,
  spec_stem TEXT NOT NULL,
  sort_order INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sub_sections (
  id TEXT PRIMARY KEY,
  section_pk TEXT NOT NULL,
  sub_section_id TEXT NOT NULL,
  heading TEXT NOT NULL,
  question TEXT NOT NULL,
  sort_order INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS paragraphs (
  id TEXT PRIMARY KEY,
  sub_section_pk TEXT NOT NULL,
  section_id TEXT NOT NULL,
  sub_section_id TEXT NOT NULL,
  paragraph_id TEXT NOT NULL,
  purpose TEXT NOT NULL,
  original_markdown TEXT NOT NULL,
  coverage_generated_at TEXT,
  sort_order INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS tables (
  id TEXT PRIMARY KEY,
  sub_section_pk TEXT NOT NULL,
  table_id TEXT NOT NULL,
  position TEXT NOT NULL,
  title TEXT NOT NULL,
  markdown TEXT NOT NULL,
  sort_order INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS coverage_questions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  paragraph_id TEXT NOT NULL,
  sub_section_id TEXT NOT NULL,
  paragraph_question TEXT NOT NULL,
  coverage_score REAL,
  coverage_label TEXT,
  supported_information TEXT NOT NULL DEFAULT '[]',
  missing_information TEXT NOT NULL DEFAULT '[]',
  suggested_additional_information TEXT NOT NULL DEFAULT '[]',
  coverage_explanation TEXT,
  usable_fact_ids TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS coverage_summaries (
  paragraph_id TEXT NOT NULL,
  sub_section_id TEXT NOT NULL,
  paragraph_coverage_score REAL,
  paragraph_coverage_label TEXT,
  paragraph_coverage_explanation TEXT,
  PRIMARY KEY (paragraph_id, sub_section_id)
);
CREATE TABLE IF NOT EXISTS citations (
  citation_id TEXT NOT NULL,
  section_id TEXT NOT NULL,
  fact_id TEXT,
  chunk_id TEXT,
  document_title TEXT,
  source_location TEXT,
  original_excerpt TEXT,
  PRIMARY KEY (citation_id, section_id)
);
CREATE TABLE IF NOT EXISTS chat_sessions (
  id TEXT PRIMARY KEY,
  paragraph_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_messages (
  id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL,
  role TEXT NOT NULL,
  content TEXT NOT NULL,
  sources_json TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS proposals (
  id TEXT PRIMARY KEY,
  paragraph_id TEXT NOT NULL,
  session_id TEXT,
  proposed_markdown TEXT NOT NULL,
  status TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS yjs_documents (
  name TEXT PRIMARY KEY,
  state BLOB,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS research_notes (
  id TEXT PRIMARY KEY,
  paragraph_id TEXT NOT NULL,
  message_id TEXT,
  finding TEXT NOT NULL,
  notes TEXT NOT NULL DEFAULT '',
  sources_json TEXT NOT NULL DEFAULT '[]',
  used_in_paragraph INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS report_versions (
  id TEXT PRIMARY KEY,
  report_id TEXT NOT NULL,
  name TEXT NOT NULL,
  source TEXT NOT NULL,
  paragraphs_json TEXT NOT NULL,
  tables_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE (report_id, name)
);
`);

function addColumn(table: string, column: string, spec: string): void {
  const cols = db.prepare(`PRAGMA table_info(${table})`).all() as Array<{ name: string }>;
  if (cols.some((c) => c.name === column)) return;
  db.exec(`ALTER TABLE ${table} ADD COLUMN ${column} ${spec}`);
}

addColumn("proposals", "citations_json", "TEXT");
addColumn("proposals", "research_note_id", "TEXT");

export function resetReportData(): void {
  const tables = [
    "chat_messages",
    "chat_sessions",
    "research_notes",
    "proposals",
    "coverage_questions",
    "coverage_summaries",
    "citations",
    "tables",
    "paragraphs",
    "sub_sections",
    "sections",
    "reports",
    "yjs_documents",
  ];
  for (const name of tables) {
    db.exec(`DELETE FROM ${name}`);
  }
}
