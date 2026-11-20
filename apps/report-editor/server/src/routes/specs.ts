import { randomUUID } from "node:crypto";
import { Router } from "express";
import { userFromRequest, usernameFromEmail } from "../auth.ts";
import { all, exec, one } from "../pg.ts";
import { itemSpecYamlFromStem } from "../specLookup.ts";

export const specsRouter = Router();

type SpecRequestRow = {
  id: string;
  report_id: string;
  target_type: string;
  target_id: string;
  yaml_text: string;
  comment: string;
  author_email: string;
  author_user_id: string;
  created_at: string | Date;
};

function asIso(value: string | Date): string {
  return value instanceof Date ? value.toISOString() : String(value);
}

function present(row: SpecRequestRow) {
  return {
    id: row.id,
    report_id: row.report_id,
    target_type: row.target_type,
    target_id: row.target_id,
    yaml_text: row.yaml_text,
    comment: row.comment,
    username: usernameFromEmail(row.author_email),
    created_at: asIso(row.created_at),
  };
}

specsRouter.get("/api/reports/:country/spec", async (req, res) => {
  const targetType = String(req.query.targetType || "").trim();
  const targetId = String(req.query.targetId || "").trim();
  if (targetType !== "paragraph" && targetType !== "table") {
    res.status(400).json({ error: "targetType must be paragraph or table." });
    return;
  }
  if (!targetId) {
    res.status(400).json({ error: "targetId is required." });
    return;
  }
  const stored =
    targetType === "paragraph"
      ? await one<{ spec_yaml: string | null; spec_stem: string }>(
          `SELECT p.spec_yaml, s.spec_stem
           FROM editor.paragraphs p
           JOIN editor.sub_sections sub ON sub.id = p.sub_section_pk
           JOIN editor.sections s ON s.id = sub.section_pk
           WHERE s.report_id = $1 AND p.paragraph_id = $2
           LIMIT 1`,
          [req.params.country, targetId],
        )
      : await one<{ spec_yaml: string | null; spec_stem: string }>(
          `SELECT t.spec_yaml, s.spec_stem
           FROM editor.tables t
           JOIN editor.sub_sections sub ON sub.id = t.sub_section_pk
           JOIN editor.sections s ON s.id = sub.section_pk
           WHERE s.report_id = $1 AND t.table_id = $2
           LIMIT 1`,
          [req.params.country, targetId],
        );
  const yamlText =
    (stored?.spec_yaml || "").trim() ||
    itemSpecYamlFromStem(stored?.spec_stem || "", targetType, targetId);
  if (!yamlText) {
    res.status(404).json({ error: "No prompt spec was found for this item." });
    return;
  }
  res.json({ yamlText });
});

specsRouter.get("/api/reports/:country/spec-requests", async (req, res) => {
  const targetType = String(req.query.targetType || "").trim();
  const targetId = String(req.query.targetId || "").trim();
  if (!targetType || !targetId) {
    res.status(400).json({ error: "targetType and targetId are required." });
    return;
  }
  const rows = await all<SpecRequestRow>(
    `SELECT * FROM editor.spec_edit_requests
     WHERE report_id = $1 AND target_type = $2 AND target_id = $3
     ORDER BY created_at DESC`,
    [req.params.country, targetType, targetId],
  );
  res.json({ requests: rows.map(present) });
});

specsRouter.post("/api/reports/:country/spec-requests", async (req, res) => {
  const user = userFromRequest(req);
  const targetType = String(req.body?.targetType || "").trim();
  const targetId = String(req.body?.targetId || "").trim();
  const yamlText = String(req.body?.yamlText || "");
  const comment = String(req.body?.comment || "").trim();
  if (!targetType || !targetId) {
    res.status(400).json({ error: "targetType and targetId are required." });
    return;
  }
  if (targetType !== "paragraph" && targetType !== "table") {
    res.status(400).json({ error: "targetType must be paragraph or table." });
    return;
  }
  const report = await one<{ id: string }>(
    `SELECT id FROM editor.reports WHERE id = $1`,
    [req.params.country],
  );
  if (!report) {
    res.status(404).json({ error: `Report ${req.params.country} is not imported.` });
    return;
  }
  const id = randomUUID();
  await exec(
    `INSERT INTO editor.spec_edit_requests
       (id, report_id, target_type, target_id, yaml_text, comment,
        author_email, author_user_id, created_at)
     VALUES ($1, $2, $3, $4, $5, $6, $7, $8, NOW())`,
    [
      id,
      req.params.country,
      targetType,
      targetId,
      yamlText,
      comment,
      user.email,
      user.userId,
    ],
  );
  const row = await one<SpecRequestRow>(
    `SELECT * FROM editor.spec_edit_requests WHERE id = $1`,
    [id],
  );
  res.json(row ? present(row) : { id });
});
