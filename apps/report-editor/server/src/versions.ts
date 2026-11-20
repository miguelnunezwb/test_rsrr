import fs from "node:fs";
import { randomUUID } from "node:crypto";
import type { DatabaseSync } from "node:sqlite";
import { silverPath, silverRunPath } from "./paths.ts";

export type VersionSource = "run" | "user";

export type VersionSummary = {
  id: string;
  name: string;
  source: VersionSource;
  created_at: string;
};

export type VersionMaps = {
  paragraphs: Record<string, string>;
  tables: Record<string, string>;
};

export type VersionRecord = VersionSummary &
  VersionMaps & {
    report_id: string;
  };

export const REPORT_VERSIONS_SQL = `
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
`;

export function toRunStamp(input?: string | Date | null): string {
  const moment = input == null || input === "" ? new Date() : new Date(input);
  if (Number.isNaN(moment.getTime())) {
    return toRunStamp(new Date());
  }
  return `${moment.toISOString().slice(0, 19).replace(/[-:]/g, "")}Z`;
}

export function preferredRunStamp(candidates: Iterable<string>): string {
  const stamps: string[] = [];
  for (const raw of candidates) {
    const text = String(raw || "").trim();
    if (!text) continue;
    const moment = new Date(text);
    if (Number.isNaN(moment.getTime())) continue;
    stamps.push(toRunStamp(moment));
  }
  if (!stamps.length) return toRunStamp();
  return stamps.reduce((latest, stamp) => (stamp > latest ? stamp : latest));
}

export function uniqueVersionName(
  base: string,
  existing: Iterable<string>,
): string {
  const taken = new Set(existing);
  if (!taken.has(base)) return base;
  let number = 2;
  while (taken.has(`${base}_${number}`)) {
    number += 1;
  }
  return `${base}_${number}`;
}

function collectEditTimestamps(country: string, sectionFs: string): string[] {
  const file = silverPath("editing", country, sectionFs);
  if (!fs.existsSync(file)) return [];
  try {
    const raw = JSON.parse(fs.readFileSync(file, "utf8")) as {
      sub_sections?: Array<{ _meta?: { call_ts_end?: string } }>;
    };
    const out: string[] = [];
    for (const sub of raw.sub_sections || []) {
      const stamp = sub._meta?.call_ts_end;
      if (stamp) out.push(stamp);
    }
    return out;
  } catch {
    return [];
  }
}

export function readSilverRunStamp(country: string): string {
  const candidates: string[] = [];
  for (const sectionFs of ["3_1", "3_2"]) {
    const file = silverRunPath(country, sectionFs);
    if (fs.existsSync(file)) {
      try {
        const raw = JSON.parse(fs.readFileSync(file, "utf8")) as {
          run_timestamp?: string;
        };
        if (raw.run_timestamp) candidates.push(raw.run_timestamp);
      } catch {
        // Skip a broken run file and keep looking at edit timestamps.
      }
    }
    candidates.push(...collectEditTimestamps(country, sectionFs));
  }
  return preferredRunStamp(candidates);
}

export function listVersionNames(
  database: DatabaseSync,
  reportId: string,
): string[] {
  const rows = database
    .prepare(`SELECT name FROM report_versions WHERE report_id = ?`)
    .all(reportId) as Array<{ name: string }>;
  return rows.map((row) => row.name);
}

export function listVersions(
  database: DatabaseSync,
  reportId: string,
): VersionSummary[] {
  return database
    .prepare(
      `SELECT id, name, source, created_at
       FROM report_versions
       WHERE report_id = ?
       ORDER BY created_at DESC, name DESC`,
    )
    .all(reportId) as VersionSummary[];
}

export function getVersion(
  database: DatabaseSync,
  reportId: string,
  id: string,
): VersionRecord | undefined {
  const row = database
    .prepare(
      `SELECT id, report_id, name, source, paragraphs_json, tables_json, created_at
       FROM report_versions
       WHERE report_id = ? AND id = ?`,
    )
    .get(reportId, id) as
    | {
        id: string;
        report_id: string;
        name: string;
        source: VersionSource;
        paragraphs_json: string;
        tables_json: string;
        created_at: string;
      }
    | undefined;
  if (!row) return undefined;
  return {
    id: row.id,
    report_id: row.report_id,
    name: row.name,
    source: row.source,
    created_at: row.created_at,
    paragraphs: parseMaps(row.paragraphs_json),
    tables: parseMaps(row.tables_json),
  };
}

export function importedContent(
  database: DatabaseSync,
  reportId: string,
): VersionMaps {
  const paraRows = database
    .prepare(
      `SELECT p.paragraph_id, p.original_markdown
       FROM paragraphs p
       JOIN sub_sections s ON s.id = p.sub_section_pk
       JOIN sections sec ON sec.id = s.section_pk
       WHERE sec.report_id = ?`,
    )
    .all(reportId) as Array<{ paragraph_id: string; original_markdown: string }>;
  const tableRows = database
    .prepare(
      `SELECT t.table_id, t.markdown
       FROM tables t
       JOIN sub_sections s ON s.id = t.sub_section_pk
       JOIN sections sec ON sec.id = s.section_pk
       WHERE sec.report_id = ?`,
    )
    .all(reportId) as Array<{ table_id: string; markdown: string }>;
  const paragraphs: Record<string, string> = {};
  for (const row of paraRows) {
    paragraphs[row.paragraph_id] = row.original_markdown;
  }
  const tables: Record<string, string> = {};
  for (const row of tableRows) {
    tables[row.table_id] = row.markdown;
  }
  return { paragraphs, tables };
}

export function saveVersion(
  database: DatabaseSync,
  opts: {
    reportId: string;
    source: VersionSource;
    paragraphs: Record<string, string>;
    tables: Record<string, string>;
    stampInput?: string | Date | null;
    name?: string;
  },
): VersionSummary {
  const names = listVersionNames(database, opts.reportId);
  const name =
    opts.name || uniqueVersionName(toRunStamp(opts.stampInput), names);
  const createdAt = new Date().toISOString();
  const id = randomUUID();
  database
    .prepare(
      `INSERT INTO report_versions
       (id, report_id, name, source, paragraphs_json, tables_json, created_at)
       VALUES (?, ?, ?, ?, ?, ?, ?)`,
    )
    .run(
      id,
      opts.reportId,
      name,
      opts.source,
      JSON.stringify(opts.paragraphs),
      JSON.stringify(opts.tables),
      createdAt,
    );
  return { id, name, source: opts.source, created_at: createdAt };
}

export function seedRunVersion(
  database: DatabaseSync,
  reportId: string,
  country: string,
): VersionSummary | null {
  const stamp = readSilverRunStamp(country);
  const names = listVersionNames(database, reportId);
  if (names.includes(stamp)) return null;
  const maps = importedContent(database, reportId);
  return saveVersion(database, {
    reportId,
    source: "run",
    name: stamp,
    paragraphs: maps.paragraphs,
    tables: maps.tables,
  });
}

export function ensureInitialVersion(
  database: DatabaseSync,
  reportId: string,
  country: string,
): VersionSummary[] {
  const existing = listVersions(database, reportId);
  if (existing.length > 0) return existing;
  seedRunVersion(database, reportId, country);
  return listVersions(database, reportId);
}

function parseMaps(raw: string): Record<string, string> {
  try {
    const parsed = JSON.parse(raw) as Record<string, string>;
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}
