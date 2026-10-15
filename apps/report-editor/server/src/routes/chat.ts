import { randomUUID } from "node:crypto";
import { Router } from "express";
import { stripFence } from "../../../shared/tableMarkdown.ts";
import { db } from "../db.ts";
import { createOpenAiClient } from "../llmOpenAi.ts";
import { loadPrompt } from "../prompts.ts";
import {
  draftsFromSources,
  insertWebCitations,
  type ChatSource,
  type WebCitationDraft,
} from "../webCitations.ts";

const llm = createOpenAiClient();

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
};

const HOW_KINDS = new Set(["append", "fold", "rewrite", "other"]);

function loadParagraph(paragraphId: string): ParagraphRow | undefined {
  return db
    .prepare(
      `SELECT p.*, s.heading, s.question, sec.title as section_title, sec.section_id
       FROM paragraphs p
       JOIN sub_sections s ON s.id = p.sub_section_pk
       JOIN sections sec ON sec.id = s.section_pk
       WHERE p.paragraph_id = ?`,
    )
    .get(paragraphId) as ParagraphRow | undefined;
}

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

function getOrCreateSession(paragraphId: string, kind: string): string {
  const existing = db
    .prepare(
      `SELECT id FROM chat_sessions WHERE paragraph_id = ? AND kind = ? ORDER BY created_at DESC LIMIT 1`,
    )
    .get(paragraphId, kind) as { id: string } | undefined;
  if (existing) return existing.id;
  const id = randomUUID();
  db.prepare(
    `INSERT INTO chat_sessions (id, paragraph_id, kind, created_at) VALUES (?, ?, ?, ?)`,
  ).run(id, paragraphId, kind, nowIso());
  return id;
}

chatRouter.get("/api/paragraphs/:id/chat", (req, res) => {
  const kind = String(req.query.kind || "ai_edit");
  const sessionId = getOrCreateSession(req.params.id, kind);
  const messages = db
    .prepare(
      `SELECT id, role, content, sources_json, created_at FROM chat_messages WHERE session_id = ? ORDER BY created_at`,
    )
    .all(sessionId);
  const proposals = db
    .prepare(
      `SELECT id, proposed_markdown, status, created_at FROM proposals WHERE paragraph_id = ? AND session_id = ? ORDER BY created_at`,
    )
    .all(req.params.id, sessionId);
  res.json({ sessionId, messages, proposals, aiConfigured: llm.configured });
});

chatRouter.post("/api/paragraphs/:id/chat", async (req, res) => {
  try {
    if (!llm.configured) {
      res.status(503).json({ error: "AI is not configured. Set OPENAI_API_KEY." });
      return;
    }
    const paragraphId = req.params.id;
    const kind = req.body?.kind === "web_research" ? "web_research" : "ai_edit";
    if (kind === "web_research" && !llm.webSearchSupported) {
      res.status(503).json({
        error: "Web search is not supported for the current OpenAI model.",
      });
      return;
    }
    const userMessage = String(req.body?.message || "").trim();
    if (!userMessage) {
      res.status(400).json({ error: "Message is required." });
      return;
    }
    const currentMarkdown = String(req.body?.currentMarkdown || "");
    const sessionId = String(req.body?.sessionId || getOrCreateSession(paragraphId, kind));

    const para = loadParagraph(paragraphId);
    if (!para) {
      res.status(404).json({ error: `Unknown paragraph ${paragraphId}` });
      return;
    }

    const questions = db
      .prepare(
        `SELECT * FROM coverage_questions WHERE paragraph_id = ? AND sub_section_id = ?`,
      )
      .all(paragraphId, para.sub_section_id);
    const citations = db
      .prepare(`SELECT * FROM citations WHERE section_id = ?`)
      .all(para.section_id);
    const history = db
      .prepare(
        `SELECT role, content FROM chat_messages WHERE session_id = ? ORDER BY created_at`,
      )
      .all(sessionId) as Array<{ role: string; content: string }>;

    const promptId =
      kind === "web_research"
        ? "reporting.editor_web_research"
        : "reporting.editor_ai_edit";
    const system = loadPrompt(promptId);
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

    db.prepare(
      `INSERT INTO chat_messages (id, session_id, role, content, sources_json, created_at)
       VALUES (?, ?, 'user', ?, NULL, ?)`,
    ).run(randomUUID(), sessionId, userMessage, nowIso());

    const result = await llm.complete({
      webSearch: kind === "web_research",
      skipClosing: kind === "web_research",
      messages: [
        { role: "system", content: system },
        {
          role: "user",
          content: `Context JSON:\n${context}`,
        },
        ...history.map((m) => ({
          role: m.role as "user" | "assistant",
          content: m.content,
        })),
        { role: "user", content: userMessage },
      ],
    });

    const messageId = randomUUID();
    db.prepare(
      `INSERT INTO chat_messages (id, session_id, role, content, sources_json, created_at)
       VALUES (?, ?, 'assistant', ?, ?, ?)`,
    ).run(
      messageId,
      sessionId,
      result.assistant_text,
      JSON.stringify(result.sources),
      nowIso(),
    );

    let proposal = null;
    if (result.proposed_markdown) {
      const proposalId = randomUUID();
      db.prepare(
        `INSERT INTO proposals (id, paragraph_id, session_id, proposed_markdown, status, created_at)
         VALUES (?, ?, ?, ?, 'pending', ?)`,
      ).run(proposalId, paragraphId, sessionId, result.proposed_markdown, nowIso());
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

chatRouter.post("/api/paragraphs/:id/proposals/:proposalId/apply", (req, res) => {
  const row = db
    .prepare(`SELECT * FROM proposals WHERE id = ? AND paragraph_id = ?`)
    .get(req.params.proposalId, req.params.id) as
    | {
        id: string;
        proposed_markdown: string;
        status: string;
        citations_json?: string | null;
        research_note_id?: string | null;
      }
    | undefined;
  if (!row) {
    res.status(404).json({ error: "Proposal not found." });
    return;
  }
  const drafts = parseJson<WebCitationDraft[]>(row.citations_json, []);
  const citations = insertWebCitations(drafts);
  if (row.research_note_id) {
    db.prepare(`UPDATE research_notes SET used_in_paragraph = 1 WHERE id = ?`).run(
      row.research_note_id,
    );
  }
  db.prepare(`UPDATE proposals SET status = 'applied' WHERE id = ?`).run(row.id);
  db.prepare(
    `UPDATE proposals SET status = 'discarded' WHERE paragraph_id = ? AND id != ? AND status = 'pending'`,
  ).run(req.params.id, row.id);
  res.json({
    proposalId: row.id,
    proposed_markdown: row.proposed_markdown,
    status: "applied",
    citations,
    research_note_id: row.research_note_id || null,
  });
});

chatRouter.post("/api/paragraphs/:id/proposals/:proposalId/discard", (req, res) => {
  db.prepare(
    `UPDATE proposals SET status = 'discarded' WHERE id = ? AND paragraph_id = ?`,
  ).run(req.params.proposalId, req.params.id);
  res.json({ status: "discarded" });
});

chatRouter.post("/api/paragraphs/:id/incorporate", async (req, res) => {
  try {
    if (!llm.configured) {
      res.status(503).json({ error: "AI is not configured. Set OPENAI_API_KEY." });
      return;
    }
    const paragraphId = req.params.id;
    const para = loadParagraph(paragraphId);
    if (!para) {
      res.status(404).json({ error: `Unknown paragraph ${paragraphId}` });
      return;
    }
    const finding = String(req.body?.finding || "").trim();
    if (!finding) {
      res.status(400).json({ error: "Finding is required." });
      return;
    }
    const how = String(req.body?.how || "");
    if (!HOW_KINDS.has(how)) {
      res.status(400).json({ error: "A how option is required." });
      return;
    }
    const notes = String(req.body?.notes || "").trim();
    const currentMarkdown = String(req.body?.currentMarkdown || para.original_markdown);
    const sources = parseSources(req.body?.sources);
    const sessionId = String(
      req.body?.sessionId || getOrCreateSession(paragraphId, "web_research"),
    );
    const researchNoteId = req.body?.researchNoteId
      ? String(req.body.researchNoteId)
      : null;

    const drafts = draftsFromSources(para.section_id, sources, finding);
    const webCitations = drafts.map((d) => ({
      citation_id: d.citation_id,
      title: d.document_title,
      url: d.source_location,
    }));

    const system = loadPrompt("reporting.editor_web_incorporate");
    const context = JSON.stringify(
      {
        section_title: para.section_title,
        subsection_heading: para.heading,
        subsection_question: para.question,
        paragraph_id: paragraphId,
        purpose: para.purpose,
        current_markdown: currentMarkdown,
        finding,
        how,
        notes,
        web_citations: webCitations,
      },
      null,
      2,
    );

    const instruction =
      how === "append"
        ? "Add a sentence at the end that uses the finding."
        : how === "fold"
          ? "Fold the finding into an existing sentence."
          : how === "rewrite"
            ? "Rewrite the whole paragraph using the finding."
            : notes || "Follow the notes to add the finding.";

    const result = await llm.complete({
      skipClosing: true,
      messages: [
        { role: "system", content: system },
        { role: "user", content: `Context JSON:\n${context}` },
        { role: "user", content: instruction },
      ],
    });

    let proposal = null;
    if (result.proposed_markdown) {
      const proposalId = randomUUID();
      db.prepare(
        `INSERT INTO proposals
          (id, paragraph_id, session_id, proposed_markdown, status, created_at, citations_json, research_note_id)
         VALUES (?, ?, ?, ?, 'pending', ?, ?, ?)`,
      ).run(
        proposalId,
        paragraphId,
        sessionId,
        result.proposed_markdown,
        nowIso(),
        JSON.stringify(drafts),
        researchNoteId,
      );
      proposal = {
        id: proposalId,
        proposed_markdown: result.proposed_markdown,
        status: "pending",
      };
    }

    res.json({
      sessionId,
      assistant_text: result.assistant_text,
      sources,
      proposal,
    });
  } catch (err) {
    res.status(500).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

chatRouter.get("/api/paragraphs/:id/research", (req, res) => {
  const rows = db
    .prepare(
      `SELECT id, paragraph_id, message_id, finding, notes, sources_json, used_in_paragraph, created_at
       FROM research_notes WHERE paragraph_id = ? ORDER BY created_at DESC`,
    )
    .all(req.params.id) as Array<{
    id: string;
    paragraph_id: string;
    message_id: string | null;
    finding: string;
    notes: string;
    sources_json: string;
    used_in_paragraph: number;
    created_at: string;
  }>;
  res.json({
    notes: rows.map((row) => ({
      id: row.id,
      paragraph_id: row.paragraph_id,
      message_id: row.message_id,
      finding: row.finding,
      notes: row.notes,
      sources: parseJson<ChatSource[]>(row.sources_json, []),
      used_in_paragraph: Boolean(row.used_in_paragraph),
      created_at: row.created_at,
    })),
  });
});

chatRouter.post("/api/paragraphs/:id/research", (req, res) => {
  const paragraphId = req.params.id;
  const para = loadParagraph(paragraphId);
  if (!para) {
    res.status(404).json({ error: `Unknown paragraph ${paragraphId}` });
    return;
  }
  const finding = String(req.body?.finding || "").trim();
  if (!finding) {
    res.status(400).json({ error: "Finding is required." });
    return;
  }
  const notes = String(req.body?.notes || "").trim();
  const sources = parseSources(req.body?.sources);
  const messageId = req.body?.messageId ? String(req.body.messageId) : null;
  if (messageId) {
    const existing = db
      .prepare(
        `SELECT id FROM research_notes WHERE paragraph_id = ? AND message_id = ?`,
      )
      .get(paragraphId, messageId) as { id: string } | undefined;
    if (existing) {
      const row = db
        .prepare(
          `SELECT id, paragraph_id, message_id, finding, notes, sources_json, used_in_paragraph, created_at
           FROM research_notes WHERE id = ?`,
        )
        .get(existing.id) as {
        id: string;
        paragraph_id: string;
        message_id: string | null;
        finding: string;
        notes: string;
        sources_json: string;
        used_in_paragraph: number;
        created_at: string;
      };
      res.json({
        id: row.id,
        paragraph_id: row.paragraph_id,
        message_id: row.message_id,
        finding: row.finding,
        notes: row.notes,
        sources: parseJson<ChatSource[]>(row.sources_json, []),
        used_in_paragraph: Boolean(row.used_in_paragraph),
        created_at: row.created_at,
      });
      return;
    }
  }
  const id = randomUUID();
  db.prepare(
    `INSERT INTO research_notes
      (id, paragraph_id, message_id, finding, notes, sources_json, used_in_paragraph, created_at)
     VALUES (?, ?, ?, ?, ?, ?, 0, ?)`,
  ).run(id, paragraphId, messageId, finding, notes, JSON.stringify(sources), nowIso());
  res.json({
    id,
    paragraph_id: paragraphId,
    message_id: messageId,
    finding,
    notes,
    sources,
    used_in_paragraph: false,
    created_at: nowIso(),
  });
});

chatRouter.delete("/api/paragraphs/:id/research", (req, res) => {
  const paragraphId = req.params.id;
  const para = loadParagraph(paragraphId);
  if (!para) {
    res.status(404).json({ error: `Unknown paragraph ${paragraphId}` });
    return;
  }
  db.prepare(`DELETE FROM research_notes WHERE paragraph_id = ?`).run(paragraphId);
  res.json({ deleted: true, paragraph_id: paragraphId });
});

chatRouter.delete("/api/research", (_req, res) => {
  db.prepare(`DELETE FROM research_notes`).run();
  res.json({ deleted: true });
});

chatRouter.post("/api/tables/:id/chat", async (req, res) => {
  try {
    if (!llm.configured) {
      res.status(503).json({ error: "AI is not configured. Set OPENAI_API_KEY." });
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
      req.body?.sessionId || getOrCreateSession(tableId, "table_ai_edit"),
    );

    const table = db
      .prepare(
        `SELECT t.*, s.heading, s.question, sec.title as section_title, sec.section_id
         FROM tables t
         JOIN sub_sections s ON s.id = t.sub_section_pk
         JOIN sections sec ON sec.id = s.section_pk
         WHERE t.table_id = ?`,
      )
      .get(tableId) as
      | {
          table_id: string;
          title: string;
          markdown: string;
          heading: string;
          question: string;
          section_title: string;
          section_id: string;
        }
      | undefined;
    if (!table) {
      res.status(404).json({ error: `Unknown table ${tableId}` });
      return;
    }

    const citations = db
      .prepare(`SELECT * FROM citations WHERE section_id = ?`)
      .all(table.section_id);
    const history = db
      .prepare(
        `SELECT role, content FROM chat_messages WHERE session_id = ? ORDER BY created_at`,
      )
      .all(sessionId) as Array<{ role: string; content: string }>;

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

    db.prepare(
      `INSERT INTO chat_messages (id, session_id, role, content, sources_json, created_at)
       VALUES (?, ?, 'user', ?, NULL, ?)`,
    ).run(randomUUID(), sessionId, userMessage, nowIso());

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

    db.prepare(
      `INSERT INTO chat_messages (id, session_id, role, content, sources_json, created_at)
       VALUES (?, ?, 'assistant', ?, ?, ?)`,
    ).run(
      randomUUID(),
      sessionId,
      result.assistant_text,
      JSON.stringify(result.sources),
      nowIso(),
    );

    let proposal = null;
    if (result.proposed_markdown) {
      const proposed = stripFence(result.proposed_markdown);
      const proposalId = randomUUID();
      db.prepare(
        `INSERT INTO proposals (id, paragraph_id, session_id, proposed_markdown, status, created_at)
         VALUES (?, ?, ?, ?, 'pending', ?)`,
      ).run(proposalId, tableId, sessionId, proposed, nowIso());
      proposal = {
        id: proposalId,
        proposed_markdown: proposed,
        status: "pending",
      };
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

chatRouter.post("/api/tables/:id/proposals/:proposalId/apply", (req, res) => {
  const row = db
    .prepare(`SELECT * FROM proposals WHERE id = ? AND paragraph_id = ?`)
    .get(req.params.proposalId, req.params.id) as
    | { id: string; proposed_markdown: string; status: string }
    | undefined;
  if (!row) {
    res.status(404).json({ error: "Proposal not found." });
    return;
  }
  db.prepare(`UPDATE proposals SET status = 'applied' WHERE id = ?`).run(row.id);
  db.prepare(
    `UPDATE proposals SET status = 'discarded' WHERE paragraph_id = ? AND id != ? AND status = 'pending'`,
  ).run(req.params.id, row.id);
  res.json({
    proposalId: row.id,
    proposed_markdown: row.proposed_markdown,
    status: "applied",
  });
});

chatRouter.post("/api/tables/:id/proposals/:proposalId/discard", (req, res) => {
  db.prepare(
    `UPDATE proposals SET status = 'discarded' WHERE id = ? AND paragraph_id = ?`,
  ).run(req.params.proposalId, req.params.id);
  res.json({ status: "discarded" });
});
