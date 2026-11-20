import { randomUUID } from "node:crypto";
import { all, exec, one } from "./pg.ts";

export type VersionSource = "run" | "user";

export type VersionSummary = {
  id: string;
  name: string;
  source: VersionSource;
  created_at: string;
  owner_user_id: string | null;
  owner_email: string | null;
};

export type VersionMaps = {
  paragraphs: Record<string, string>;
  tables: Record<string, string>;
};

export type VersionRecord = VersionSummary &
  VersionMaps & {
    report_id: string;
  };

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

function asIso(value: string | Date): string {
  if (value instanceof Date) return value.toISOString();
  return new Date(value).toISOString();
}

function parseMaps(raw: unknown): Record<string, string> {
  if (raw && typeof raw === "object" && !Array.isArray(raw)) {
    const out: Record<string, string> = {};
    for (const [key, value] of Object.entries(raw as Record<string, unknown>)) {
      out[key] = String(value ?? "");
    }
    return out;
  }
  if (typeof raw === "string") {
    try {
      return parseMaps(JSON.parse(raw));
    } catch {
      return {};
    }
  }
  return {};
}

export async function listVersionNames(reportId: string): Promise<string[]> {
  const rows = await all<{ name: string }>(
    `SELECT name FROM editor.report_versions WHERE report_id = $1`,
    [reportId],
  );
  return rows.map((row) => row.name);
}

export async function listVersions(reportId: string): Promise<VersionSummary[]> {
  const rows = await all<{
    id: string;
    name: string;
    source: VersionSource;
    created_at: string | Date;
    owner_user_id: string | null;
    owner_email: string | null;
  }>(
    `SELECT id, name, source, created_at, owner_user_id, owner_email
     FROM editor.report_versions
     WHERE report_id = $1
     ORDER BY created_at DESC, name DESC`,
    [reportId],
  );
  return rows.map((row) => ({
    ...row,
    created_at: asIso(row.created_at),
  }));
}

export async function getVersion(
  reportId: string,
  id: string,
): Promise<VersionRecord | undefined> {
  const row = await one<{
    id: string;
    report_id: string;
    name: string;
    source: VersionSource;
    created_at: string | Date;
    owner_user_id: string | null;
    owner_email: string | null;
    paragraphs_json: unknown;
    tables_json: unknown;
  }>(
    `SELECT id, report_id, name, source, created_at, owner_user_id, owner_email,
            paragraphs_json, tables_json
     FROM editor.report_versions
     WHERE report_id = $1 AND id = $2`,
    [reportId, id],
  );
  if (!row) return undefined;
  return {
    id: row.id,
    report_id: row.report_id,
    name: row.name,
    source: row.source,
    created_at: asIso(row.created_at),
    owner_user_id: row.owner_user_id,
    owner_email: row.owner_email,
    paragraphs: parseMaps(row.paragraphs_json),
    tables: parseMaps(row.tables_json),
  };
}

export async function saveVersion(opts: {
  reportId: string;
  source: VersionSource;
  paragraphs: Record<string, string>;
  tables: Record<string, string>;
  stampInput?: string | Date | null;
  name?: string;
  ownerUserId?: string | null;
  ownerEmail?: string | null;
  copyCommentsFrom?: string | null;
}): Promise<VersionSummary> {
  const names = await listVersionNames(opts.reportId);
  const name =
    opts.name || uniqueVersionName(toRunStamp(opts.stampInput), names);
  const createdAt = new Date().toISOString();
  const id = randomUUID();
  await exec(
    `INSERT INTO editor.report_versions
       (id, report_id, name, source, owner_user_id, owner_email,
        paragraphs_json, tables_json, created_at)
     VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb, $8::jsonb, $9)`,
    [
      id,
      opts.reportId,
      name,
      opts.source,
      opts.ownerUserId ?? null,
      opts.ownerEmail ?? null,
      JSON.stringify(opts.paragraphs),
      JSON.stringify(opts.tables),
      createdAt,
    ],
  );
  if (opts.copyCommentsFrom) {
    await copyOpenComments(opts.reportId, opts.copyCommentsFrom, id);
  }
  return {
    id,
    name,
    source: opts.source,
    created_at: createdAt,
    owner_user_id: opts.ownerUserId ?? null,
    owner_email: opts.ownerEmail ?? null,
  };
}

export async function copyOpenComments(
  reportId: string,
  fromVersionId: string,
  toVersionId: string,
): Promise<void> {
  const roots = await all<{
    id: string;
    paragraph_id: string;
    thread_id: string;
    body: string;
    quote: string;
    author_email: string;
    author_user_id: string;
    created_at: string | Date;
    status: string;
  }>(
    `SELECT id, paragraph_id, thread_id, body, quote, author_email, author_user_id,
            created_at, status
     FROM editor.comments
     WHERE report_id = $1 AND version_id = $2 AND parent_id IS NULL AND status = 'open'`,
    [reportId, fromVersionId],
  );
  for (const root of roots) {
    const newThreadId = randomUUID();
    const newRootId = randomUUID();
    await exec(
      `INSERT INTO editor.comments
         (id, report_id, version_id, paragraph_id, thread_id, parent_id, body, quote,
          author_email, author_user_id, created_at, status)
       VALUES ($1, $2, $3, $4, $5, NULL, $6, $7, $8, $9, $10, 'open')`,
      [
        newRootId,
        reportId,
        toVersionId,
        root.paragraph_id,
        newThreadId,
        root.body,
        root.quote,
        root.author_email,
        root.author_user_id,
        asIso(root.created_at),
      ],
    );
    const replies = await all<{
      body: string;
      quote: string;
      author_email: string;
      author_user_id: string;
      created_at: string | Date;
    }>(
      `SELECT body, quote, author_email, author_user_id, created_at
       FROM editor.comments
       WHERE thread_id = $1 AND parent_id = $2
       ORDER BY created_at`,
      [root.thread_id, root.id],
    );
    for (const reply of replies) {
      await exec(
        `INSERT INTO editor.comments
           (id, report_id, version_id, paragraph_id, thread_id, parent_id, body, quote,
            author_email, author_user_id, created_at, status)
         VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, 'open')`,
        [
          randomUUID(),
          reportId,
          toVersionId,
          root.paragraph_id,
          newThreadId,
          newRootId,
          reply.body,
          reply.quote,
          reply.author_email,
          reply.author_user_id,
          asIso(reply.created_at),
        ],
      );
    }
  }
}

export async function importedContent(reportId: string): Promise<VersionMaps> {
  const paraRows = await all<{ paragraph_id: string; original_markdown: string }>(
    `SELECT p.paragraph_id, p.original_markdown
     FROM editor.paragraphs p
     JOIN editor.sub_sections s ON s.id = p.sub_section_pk
     JOIN editor.sections sec ON sec.id = s.section_pk
     WHERE sec.report_id = $1`,
    [reportId],
  );
  const tableRows = await all<{ table_id: string; markdown: string }>(
    `SELECT t.table_id, t.markdown
     FROM editor.tables t
     JOIN editor.sub_sections s ON s.id = t.sub_section_pk
     JOIN editor.sections sec ON sec.id = s.section_pk
     WHERE sec.report_id = $1`,
    [reportId],
  );
  const paragraphs: Record<string, string> = {};
  for (const row of paraRows) paragraphs[row.paragraph_id] = row.original_markdown;
  const tables: Record<string, string> = {};
  for (const row of tableRows) tables[row.table_id] = row.markdown;
  return { paragraphs, tables };
}
