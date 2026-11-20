import { all, exec, one } from "./pg.ts";
import type { VersionMaps } from "./versions.ts";

export type UserDraft = VersionMaps & {
  loaded_version_id: string | null;
  updated_at: string;
};

export async function getDraft(
  reportId: string,
  userId: string,
): Promise<UserDraft | undefined> {
  const row = await one<{
    loaded_version_id: string | null;
    paragraphs_json: unknown;
    tables_json: unknown;
    updated_at: string | Date;
  }>(
    `SELECT loaded_version_id, paragraphs_json, tables_json, updated_at
     FROM editor.user_drafts
     WHERE report_id = $1 AND user_id = $2`,
    [reportId, userId],
  );
  if (!row) return undefined;
  return {
    loaded_version_id: row.loaded_version_id,
    paragraphs: asMap(row.paragraphs_json),
    tables: asMap(row.tables_json),
    updated_at:
      row.updated_at instanceof Date
        ? row.updated_at.toISOString()
        : String(row.updated_at),
  };
}

export async function upsertDraft(opts: {
  reportId: string;
  userId: string;
  email: string;
  paragraphs: Record<string, string>;
  tables: Record<string, string>;
  loadedVersionId?: string | null;
}): Promise<void> {
  await exec(
    `INSERT INTO editor.user_drafts
       (report_id, user_id, user_email, loaded_version_id, paragraphs_json, tables_json, updated_at)
     VALUES ($1, $2, $3, $4, $5::jsonb, $6::jsonb, NOW())
     ON CONFLICT (report_id, user_id) DO UPDATE SET
       user_email = EXCLUDED.user_email,
       loaded_version_id = COALESCE(EXCLUDED.loaded_version_id, editor.user_drafts.loaded_version_id),
       paragraphs_json = EXCLUDED.paragraphs_json,
       tables_json = EXCLUDED.tables_json,
       updated_at = NOW()`,
    [
      opts.reportId,
      opts.userId,
      opts.email,
      opts.loadedVersionId ?? null,
      JSON.stringify(opts.paragraphs),
      JSON.stringify(opts.tables),
    ],
  );
}

export async function listDraftUsers(reportId: string) {
  return all<{ user_id: string; user_email: string; updated_at: string | Date }>(
    `SELECT user_id, user_email, updated_at FROM editor.user_drafts WHERE report_id = $1`,
    [reportId],
  );
}

function asMap(raw: unknown): Record<string, string> {
  if (raw && typeof raw === "object" && !Array.isArray(raw)) {
    const out: Record<string, string> = {};
    for (const [key, value] of Object.entries(raw as Record<string, unknown>)) {
      out[key] = String(value ?? "");
    }
    return out;
  }
  return {};
}
