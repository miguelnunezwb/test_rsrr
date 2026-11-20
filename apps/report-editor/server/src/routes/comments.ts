import { randomUUID } from "node:crypto";
import { Router } from "express";
import { userFromRequest } from "../auth.ts";
import { all, exec, one } from "../pg.ts";

export const commentsRouter = Router();

type CommentRow = {
  id: string;
  report_id: string;
  version_id: string;
  paragraph_id: string;
  thread_id: string;
  parent_id: string | null;
  body: string;
  quote: string;
  author_email: string;
  author_user_id: string;
  created_at: string | Date;
  status: string;
};

function asIso(value: string | Date): string {
  return value instanceof Date ? value.toISOString() : String(value);
}

function username(email: string): string {
  const at = email.indexOf("@");
  return at > 0 ? email.slice(0, at) : email;
}

function present(row: CommentRow) {
  return {
    id: row.id,
    report_id: row.report_id,
    version_id: row.version_id,
    paragraph_id: row.paragraph_id,
    thread_id: row.thread_id,
    parent_id: row.parent_id,
    body: row.body,
    quote: row.quote,
    status: row.status,
    username: username(row.author_email),
    initial: username(row.author_email).slice(0, 1).toUpperCase() || "U",
  };
}

commentsRouter.get(
  "/api/reports/:country/versions/:versionId/comments",
  async (req, res) => {
    const rows = await all<CommentRow>(
      `SELECT * FROM editor.comments
       WHERE report_id = $1 AND version_id = $2
       ORDER BY created_at`,
      [req.params.country, req.params.versionId],
    );
    res.json({ comments: rows.map(present) });
  },
);

commentsRouter.post(
  "/api/reports/:country/versions/:versionId/comments",
  async (req, res) => {
    const user = userFromRequest(req);
    const paragraphId = String(req.body?.paragraphId || "").trim();
    const body = String(req.body?.body || "").trim();
    const quote = String(req.body?.quote || "").trim();
    if (!paragraphId || !body) {
      res.status(400).json({ error: "Paragraph and comment text are required." });
      return;
    }
    const threadId = randomUUID();
    const id = randomUUID();
    await exec(
      `INSERT INTO editor.comments
         (id, report_id, version_id, paragraph_id, thread_id, parent_id, body, quote,
          author_email, author_user_id, created_at, status)
       VALUES ($1, $2, $3, $4, $5, NULL, $6, $7, $8, $9, NOW(), 'open')`,
      [
        id,
        req.params.country,
        req.params.versionId,
        paragraphId,
        threadId,
        body,
        quote,
        user.email,
        user.userId,
      ],
    );
    const row = await one<CommentRow>(
      `SELECT * FROM editor.comments WHERE id = $1`,
      [id],
    );
    res.json(row ? present(row) : { id, thread_id: threadId });
  },
);

commentsRouter.post("/api/comments/:id/replies", async (req, res) => {
  const user = userFromRequest(req);
  const body = String(req.body?.body || "").trim();
  if (!body) {
    res.status(400).json({ error: "Reply text is required." });
    return;
  }
  const root = await one<CommentRow>(
    `SELECT * FROM editor.comments WHERE id = $1`,
    [req.params.id],
  );
  if (!root || root.parent_id) {
    res.status(404).json({ error: "Thread not found." });
    return;
  }
  const id = randomUUID();
  await exec(
    `INSERT INTO editor.comments
       (id, report_id, version_id, paragraph_id, thread_id, parent_id, body, quote,
        author_email, author_user_id, created_at, status)
     VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, NOW(), 'open')`,
    [
      id,
      root.report_id,
      root.version_id,
      root.paragraph_id,
      root.thread_id,
      root.id,
      body,
      root.quote,
      user.email,
      user.userId,
    ],
  );
  const row = await one<CommentRow>(`SELECT * FROM editor.comments WHERE id = $1`, [
    id,
  ]);
  res.json(row ? present(row) : { id });
});

commentsRouter.post("/api/comments/:id/resolve", async (req, res) => {
  await exec(
    `UPDATE editor.comments SET status = 'resolved'
     WHERE id = $1 AND parent_id IS NULL`,
    [req.params.id],
  );
  res.json({ status: "resolved" });
});

commentsRouter.post("/api/comments/:id/reopen", async (req, res) => {
  await exec(
    `UPDATE editor.comments SET status = 'open'
     WHERE id = $1 AND parent_id IS NULL`,
    [req.params.id],
  );
  res.json({ status: "open" });
});

export { asIso };
