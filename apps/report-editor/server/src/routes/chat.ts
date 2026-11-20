import { randomUUID } from "node:crypto";
import { Router } from "express";
import { stripFence } from "../../../shared/tableMarkdown.ts";
import { createDatabricksLlm } from "../llmDatabricks.ts";
import { all, exec, one } from "../pg.ts";
import { loadPrompt } from "../prompts.ts";
import {
  insertWebCitations,
  type ChatSource,
  type WebCitationDraft,
} from "../webCitations.ts";

const llm = createDatabricksLlm();

export const chatRouter = Router();

function nowIso(): string {
  return new Date().toISOString();
}

type ParagraphRow = {
  paragraph_id: string;
  purpose: string;
  original_markdown: string;
  heading: string;
  question: string;
  section_title: string;
  section_id: string;
  sub_section_id: string;
  report_id: string;
};

function parseSources(raw: unknown): ChatSource[] {
  if (!Array.isArray(raw)) return [];
  return raw
    .map((item) => ({
      title: String(item?.title || item?.url || "").trim(),
      url: String(item?.url || "").trim(),
      excerpt: item?.excerpt ? String(item.excerpt) : undefined,
    }))
    .filter((item) => item.url);
}

function parseJson<T>(raw: string | null | undefined, fallback: T): T {
  if (!raw) return fallback;
  try {
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
}

async function loadParagraph(paragraphId: string): Promise<ParagraphRow | undefined> {
  return one<ParagraphRow>(
    `SELECT p.*, s.heading, s.question, sec.title as section_title, sec.section_id, sec.report_id
     FROM editor.paragraphs p
     JOIN editor.sub_sections s ON s.id = p.sub_section_pk
     JOIN editor.sections sec ON sec.id = s.section_pk
     WHERE p.paragraph_id = $1`,
    [paragraphId],
  );
}

async function getOrCreateSession(paragraphId: string, kind: string): Promise<string> {
  const existing = await one<{ id: string }>(
    `SELECT id FROM editor.chat_sessions
     WHERE paragraph_id = $1 AND kind = $2 ORDER BY created_at DESC LIMIT 1`,
    [paragraphId, kind],
  );
  if (existing) return existing.id;
  const id = randomUUID();
  await exec(
    `INSERT INTO editor.chat_sessions (id, paragraph_id, kind, created_at)
     VALUES ($1, $2, $3, $4)`,
    [id, paragraphId, kind, nowIso()],
  );
  return id;
}

chatRouter.get("/api/paragraphs/:id/chat", async (req, res) => {
  const kind = String(req.query.kind || "ai_edit");
  const sessionId = await getOrCreateSession(req.params.id, kind);
  const messages = await all(
    `SELECT id, role, content, sources_json, created_at
     FROM editor.chat_messages WHERE session_id = $1 ORDER BY created_at`,
    [sessionId],
  );
  const proposals = await all(
    `SELECT id, proposed_markdown, status, created_at
     FROM editor.proposals WHERE paragraph_id = $1 AND session_id = $2 ORDER BY created_at`,
    [req.params.id, sessionId],
  );
  res.json({ sessionId, messages, proposals, aiConfigured: llm.configured });
});

chatRouter.post("/api/paragraphs/:id/chat", async (req, res) => {
  try {
    const kind = req.body?.kind === "web_research" ? "web_research" : "ai_edit";
    if (kind === "web_research") {
      res.status(503).json({
        error: "Web research is not available until MAI models are added.",
      });
      return;
    }
    if (!llm.configured) {
      res.status(503).json({ error: "AI is not configured on this app." });
      return;
    }
    const paragraphId = req.params.id;
    const userMessage = String(req.body?.message || "").trim();
    if (!userMessage) {
      res.status(400).json({ error: "Message is required." });
      return;
    }
    const currentMarkdown = String(req.body?.currentMarkdown || "");
    const sessionId = String(
      req.body?.sessionId || (await getOrCreateSession(paragraphId, kind)),
    );
    const para = await loadParagraph(paragraphId);
    if (!para) {
      res.status(404).json({ error: `Unknown paragraph ${paragraphId}` });
      return;
    }
    const questions = await all(
      `SELECT * FROM editor.coverage_questions
       WHERE paragraph_id = $1 AND sub_section_id = $2`,
      [paragraphId, para.sub_section_id],
    );
    const citations = await all(
      `SELECT * FROM editor.citations WHERE report_id = $1 AND section_id = $2`,
      [para.report_id, para.section_id],
    );
    const history = await all<{ role: string; content: string }>(
      `SELECT role, content FROM editor.chat_messages
       WHERE session_id = $1 ORDER BY created_at`,
      [sessionId],
    );
    const system = loadPrompt("reporting.editor_ai_edit");
    const context = JSON.stringify(
      {
        section_title: para.section_title,
        subsection_heading: para.heading,
        subsection_question: para.question,
        paragraph_id: paragraphId,
        purpose: para.purpose,
        current_markdown: currentMarkdown || para.original_markdown,
        coverage: questions,
        citations,
      },
      null,
      2,
    );
    await exec(
      `INSERT INTO editor.chat_messages (id, session_id, role, content, sources_json, created_at)
       VALUES ($1, $2, 'user', $3, NULL, $4)`,
      [randomUUID(), sessionId, userMessage, nowIso()],
    );
    const result = await llm.complete({
      skipClosing: false,
      messages: [
        { role: "system", content: system },
        { role: "user", content: `Context JSON:\n${context}` },
        ...history.map((m) => ({
          role: m.role as "user" | "assistant",
          content: m.content,
        })),
        { role: "user", content: userMessage },
      ],
    });
    const messageId = randomUUID();
    await exec(
      `INSERT INTO editor.chat_messages (id, session_id, role, content, sources_json, created_at)
       VALUES ($1, $2, 'assistant', $3, $4, $5)`,
      [messageId, sessionId, result.assistant_text, JSON.stringify(result.sources), nowIso()],
    );
    let proposal = null;
    if (result.proposed_markdown) {
      const proposalId = randomUUID();
      await exec(
        `INSERT INTO editor.proposals
           (id, paragraph_id, session_id, proposed_markdown, status, created_at)
         VALUES ($1, $2, $3, $4, 'pending', $5)`,
        [proposalId, paragraphId, sessionId, result.proposed_markdown, nowIso()],
      );
      proposal = {
        id: proposalId,
        proposed_markdown: result.proposed_markdown,
        status: "pending",
      };
    }
    res.json({
      sessionId,
      messageId,
      assistant_text: result.assistant_text,
      sources: result.sources,
      proposal,
    });
  } catch (err) {
    res.status(500).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

chatRouter.post("/api/paragraphs/:id/proposals/:proposalId/apply", async (req, res) => {
  const row = await one<{
    id: string;
    proposed_markdown: string;
    status: string;
    citations_json?: string | null;
    research_note_id?: string | null;
  }>(
    `SELECT * FROM editor.proposals WHERE id = $1 AND paragraph_id = $2`,
    [req.params.proposalId, req.params.id],
  );
  if (!row) {
    res.status(404).json({ error: "Proposal not found." });
    return;
  }
  const para = await loadParagraph(req.params.id);
  const drafts = parseJson<WebCitationDraft[]>(row.citations_json, []);
  const citations = para
    ? await insertWebCitations(para.report_id, drafts)
    : [];
  if (row.research_note_id) {
    await exec(
      `UPDATE editor.research_notes SET used_in_paragraph = TRUE WHERE id = $1`,
      [row.research_note_id],
    );
  }
  await exec(`UPDATE editor.proposals SET status = 'applied' WHERE id = $1`, [row.id]);
  await exec(
    `UPDATE editor.proposals SET status = 'discarded'
     WHERE paragraph_id = $1 AND id != $2 AND status = 'pending'`,
    [req.params.id, row.id],
  );
  res.json({
    proposalId: row.id,
    proposed_markdown: row.proposed_markdown,
    status: "applied",
    citations,
    research_note_id: row.research_note_id || null,
  });
});

chatRouter.post(
  "/api/paragraphs/:id/proposals/:proposalId/discard",
  async (req, res) => {
    await exec(
      `UPDATE editor.proposals SET status = 'discarded' WHERE id = $1 AND paragraph_id = $2`,
      [req.params.proposalId, req.params.id],
    );
    res.json({ status: "discarded" });
  },
);

chatRouter.post("/api/paragraphs/:id/incorporate", async (req, res) => {
  res.status(503).json({
    error: "Web research is not available until MAI models are added.",
  });
});

chatRouter.get("/api/paragraphs/:id/research", async (req, res) => {
  const rows = await all<{
    id: string;
    paragraph_id: string;
    message_id: string | null;
    finding: string;
    notes: string;
    sources_json: string;
    used_in_paragraph: boolean;
    created_at: string | Date;
  }>(
    `SELECT id, paragraph_id, message_id, finding, notes, sources_json, used_in_paragraph, created_at
     FROM editor.research_notes WHERE paragraph_id = $1 ORDER BY created_at DESC`,
    [req.params.id],
  );
  res.json({
    notes: rows.map((row) => ({
      id: row.id,
      paragraph_id: row.paragraph_id,
      message_id: row.message_id,
      finding: row.finding,
      notes: row.notes,
      sources: parseJson<ChatSource[]>(row.sources_json, []),
      used_in_paragraph: Boolean(row.used_in_paragraph),
      created_at:
        row.created_at instanceof Date
          ? row.created_at.toISOString()
          : String(row.created_at),
    })),
  });
});

chatRouter.post("/api/paragraphs/:id/research", async (req, res) => {
  res.status(503).json({
    error: "Web research is not available until MAI models are added.",
  });
});

chatRouter.delete("/api/paragraphs/:id/research", async (req, res) => {
  await exec(`DELETE FROM editor.research_notes WHERE paragraph_id = $1`, [
    req.params.id,
  ]);
  res.json({ deleted: true, paragraph_id: req.params.id });
});

chatRouter.delete("/api/research", async (_req, res) => {
  await exec(`DELETE FROM editor.research_notes`);
  res.json({ deleted: true });
});

chatRouter.post("/api/tables/:id/chat", async (req, res) => {
  try {
    if (!llm.configured) {
      res.status(503).json({ error: "AI is not configured on this app." });
      return;
    }
    const tableId = req.params.id;
    const userMessage = String(req.body?.message || "").trim();
    if (!userMessage) {
      res.status(400).json({ error: "Message is required." });
      return;
    }
    const currentMarkdown = String(req.body?.currentMarkdown || "");
    const sessionId = String(
      req.body?.sessionId || (await getOrCreateSession(tableId, "table_ai_edit")),
    );
    const table = await one<{
      table_id: string;
      title: string;
      markdown: string;
      heading: string;
      question: string;
      section_title: string;
      section_id: string;
      report_id: string;
    }>(
      `SELECT t.*, s.heading, s.question, sec.title as section_title, sec.section_id, sec.report_id
       FROM editor.tables t
       JOIN editor.sub_sections s ON s.id = t.sub_section_pk
       JOIN editor.sections sec ON sec.id = s.section_pk
       WHERE t.table_id = $1`,
      [tableId],
    );
    if (!table) {
      res.status(404).json({ error: `Unknown table ${tableId}` });
      return;
    }
    const citations = await all(
      `SELECT * FROM editor.citations WHERE report_id = $1 AND section_id = $2`,
      [table.report_id, table.section_id],
    );
    const history = await all<{ role: string; content: string }>(
      `SELECT role, content FROM editor.chat_messages
       WHERE session_id = $1 ORDER BY created_at`,
      [sessionId],
    );
    const system = loadPrompt("reporting.editor_table_ai_edit");
    const context = JSON.stringify(
      {
        section_title: table.section_title,
        subsection_heading: table.heading,
        subsection_question: table.question,
        table_id: tableId,
        title: table.title,
        current_markdown: currentMarkdown || table.markdown,
        citations,
      },
      null,
      2,
    );
    await exec(
      `INSERT INTO editor.chat_messages (id, session_id, role, content, sources_json, created_at)
       VALUES ($1, $2, 'user', $3, NULL, $4)`,
      [randomUUID(), sessionId, userMessage, nowIso()],
    );
    const result = await llm.complete({
      messages: [
        { role: "system", content: system },
        { role: "user", content: `Context JSON:\n${context}` },
        ...history.map((m) => ({
          role: m.role as "user" | "assistant",
          content: m.content,
        })),
        { role: "user", content: userMessage },
      ],
    });
    await exec(
      `INSERT INTO editor.chat_messages (id, session_id, role, content, sources_json, created_at)
       VALUES ($1, $2, 'assistant', $3, $4, $5)`,
      [
        randomUUID(),
        sessionId,
        result.assistant_text,
        JSON.stringify(result.sources),
        nowIso(),
      ],
    );
    let proposal = null;
    if (result.proposed_markdown) {
      const proposed = stripFence(result.proposed_markdown);
      const proposalId = randomUUID();
      await exec(
        `INSERT INTO editor.proposals
           (id, paragraph_id, session_id, proposed_markdown, status, created_at)
         VALUES ($1, $2, $3, $4, 'pending', $5)`,
        [proposalId, tableId, sessionId, proposed, nowIso()],
      );
      proposal = { id: proposalId, proposed_markdown: proposed, status: "pending" };
    }
    res.json({
      sessionId,
      assistant_text: result.assistant_text,
      sources: result.sources,
      proposal,
    });
  } catch (err) {
    res.status(500).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

chatRouter.post("/api/tables/:id/proposals/:proposalId/apply", async (req, res) => {
  const row = await one<{ id: string; proposed_markdown: string; status: string }>(
    `SELECT * FROM editor.proposals WHERE id = $1 AND paragraph_id = $2`,
    [req.params.proposalId, req.params.id],
  );
  if (!row) {
    res.status(404).json({ error: "Proposal not found." });
    return;
  }
  await exec(`UPDATE editor.proposals SET status = 'applied' WHERE id = $1`, [row.id]);
  await exec(
    `UPDATE editor.proposals SET status = 'discarded'
     WHERE paragraph_id = $1 AND id != $2 AND status = 'pending'`,
    [req.params.id, row.id],
  );
  res.json({
    proposalId: row.id,
    proposed_markdown: row.proposed_markdown,
    status: "applied",
  });
});

chatRouter.post("/api/tables/:id/proposals/:proposalId/discard", async (req, res) => {
  await exec(
    `UPDATE editor.proposals SET status = 'discarded' WHERE id = $1 AND paragraph_id = $2`,
    [req.params.proposalId, req.params.id],
  );
  res.json({ status: "discarded" });
});
