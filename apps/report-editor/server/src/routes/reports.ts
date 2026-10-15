import { Router } from "express";
import { db } from "../db.ts";
import { exportReport } from "../export.ts";
import { createOpenAiClient } from "../llmOpenAi.ts";
import {
  ensureInitialVersion,
  getVersion,
  saveVersion,
} from "../versions.ts";

const llm = createOpenAiClient();

function parseJson<T>(raw: string | null, fallback: T): T {
  if (!raw) return fallback;
  try {
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
}

export const reportsRouter = Router();

reportsRouter.get("/health", (_req, res) => {
  res.json({ ok: true });
});

reportsRouter.get("/api/config", (_req, res) => {
  res.json({
    aiConfigured: llm.configured,
    webSearchConfigured: llm.webSearchSupported && llm.configured,
  });
});

reportsRouter.get("/api/reports/:country", (req, res) => {
  const country = req.params.country;
  const report = db
    .prepare(`SELECT * FROM reports WHERE id = ?`)
    .get(country) as
    | { id: string; country_code: string; title: string; spec_version: string }
    | undefined;
  if (!report) {
    res.status(404).json({
      error: `Report ${country} is not imported. Run npm run import:ne.`,
    });
    return;
  }
  const sections = db
    .prepare(
      `SELECT * FROM sections WHERE report_id = ? ORDER BY sort_order`,
    )
    .all(country) as Array<{
    id: string;
    section_id: string;
    title: string;
    spec_stem: string;
  }>;

  const researchRows = db
    .prepare(
      `SELECT id, paragraph_id, message_id, finding, notes, sources_json, used_in_paragraph, created_at
       FROM research_notes ORDER BY created_at DESC`,
    )
    .all() as Array<{
    id: string;
    paragraph_id: string;
    message_id: string | null;
    finding: string;
    notes: string;
    sources_json: string;
    used_in_paragraph: number;
    created_at: string;
  }>;
  const researchByParagraph = new Map<string, typeof researchRows>();
  for (const row of researchRows) {
    const list = researchByParagraph.get(row.paragraph_id) || [];
    list.push(row);
    researchByParagraph.set(row.paragraph_id, list);
  }

  const payload = {
    report,
    aiConfigured: llm.configured,
    webSearchConfigured: llm.configured && llm.webSearchSupported,
    versions: ensureInitialVersion(db, country, country),
    citations: db
      .prepare(`SELECT * FROM citations`)
      .all() as Array<Record<string, unknown>>,
    sections: sections.map((section) => {
      const subs = db
        .prepare(
          `SELECT * FROM sub_sections WHERE section_pk = ? ORDER BY sort_order`,
        )
        .all(section.id) as Array<{
        id: string;
        sub_section_id: string;
        heading: string;
        question: string;
      }>;
      return {
        section_id: section.section_id,
        title: section.title,
        spec_stem: section.spec_stem,
        sub_sections: subs.map((sub) => {
          const paragraphs = db
            .prepare(
              `SELECT * FROM paragraphs WHERE sub_section_pk = ? ORDER BY sort_order`,
            )
            .all(sub.id) as Array<{
            paragraph_id: string;
            purpose: string;
            original_markdown: string;
            coverage_generated_at: string | null;
            section_id: string;
            sub_section_id: string;
          }>;
          const tables = db
            .prepare(
              `SELECT * FROM tables WHERE sub_section_pk = ? ORDER BY sort_order`,
            )
            .all(sub.id) as Array<{
            table_id: string;
            position: string;
            title: string;
            markdown: string;
          }>;
          return {
            sub_section_id: sub.sub_section_id,
            heading: sub.heading,
            question: sub.question,
            paragraphs: paragraphs.map((p) => {
              const summary = db
                .prepare(
                  `SELECT * FROM coverage_summaries WHERE paragraph_id = ? AND sub_section_id = ?`,
                )
                .get(p.paragraph_id, p.sub_section_id) as
                | {
                    paragraph_coverage_score: number;
                    paragraph_coverage_label: string;
                    paragraph_coverage_explanation: string;
                  }
                | undefined;
              const questions = db
                .prepare(
                  `SELECT * FROM coverage_questions WHERE paragraph_id = ? AND sub_section_id = ?`,
                )
                .all(p.paragraph_id, p.sub_section_id) as Array<{
                paragraph_question: string;
                coverage_score: number;
                coverage_label: string;
                supported_information: string;
                missing_information: string;
                suggested_additional_information: string;
                coverage_explanation: string;
                usable_fact_ids: string;
              }>;
              const usable = questions.flatMap((q) =>
                parseJson<string[]>(q.usable_fact_ids, []),
              );
              const sources =
                usable.length === 0
                  ? []
                  : (db
                      .prepare(
                        `SELECT * FROM citations WHERE section_id = ? AND fact_id IN (${usable
                          .map(() => "?")
                          .join(",")})`,
                      )
                      .all(p.section_id, ...usable) as Array<
                      Record<string, unknown>
                    >);
              return {
                paragraph_id: p.paragraph_id,
                purpose: p.purpose,
                original_markdown: p.original_markdown,
                coverage_generated_at: p.coverage_generated_at,
                coverage_summary: summary || null,
                coverage_questions: questions.map((q) => ({
                  paragraph_question: q.paragraph_question,
                  coverage_score: q.coverage_score,
                  coverage_label: q.coverage_label,
                  coverage_explanation: q.coverage_explanation,
                  supported_information: parseJson<string[]>(
                    q.supported_information,
                    [],
                  ),
                  missing_information: parseJson<string[]>(
                    q.missing_information,
                    [],
                  ),
                  suggested_additional_information: parseJson<string[]>(
                    q.suggested_additional_information,
                    [],
                  ),
                  usable_fact_ids: parseJson<string[]>(q.usable_fact_ids, []),
                })),
                coverage_sources: sources,
                research_notes: (researchByParagraph.get(p.paragraph_id) || []).map(
                  (row) => ({
                    id: row.id,
                    paragraph_id: row.paragraph_id,
                    message_id: row.message_id,
                    finding: row.finding,
                    notes: row.notes,
                    sources: parseJson<Array<{ title: string; url: string }>>(
                      row.sources_json,
                      [],
                    ),
                    used_in_paragraph: Boolean(row.used_in_paragraph),
                    created_at: row.created_at,
                  }),
                ),
              };
            }),
            tables: tables.map((t) => ({
              table_id: t.table_id,
              position: t.position,
              title: t.title,
              markdown: t.markdown,
            })),
          };
        }),
      };
    }),
  };
  res.json(payload);
});

reportsRouter.get("/api/reports/:country/versions/:id", (req, res) => {
  const version = getVersion(db, req.params.country, req.params.id);
  if (!version) {
    res.status(404).json({ error: "Version not found." });
    return;
  }
  res.json(version);
});

reportsRouter.post("/api/reports/:country/versions", (req, res) => {
  try {
    const report = db
      .prepare(`SELECT id FROM reports WHERE id = ?`)
      .get(req.params.country) as { id: string } | undefined;
    if (!report) {
      res.status(404).json({
        error: `Report ${req.params.country} is not imported. Run npm run import:ne.`,
      });
      return;
    }
    const paragraphs = (req.body?.paragraphs || {}) as Record<string, string>;
    const tables = (req.body?.tables || {}) as Record<string, string>;
    const version = saveVersion(db, {
      reportId: req.params.country,
      source: "user",
      paragraphs,
      tables,
    });
    res.json(version);
  } catch (err) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

reportsRouter.post("/api/reports/:country/export", (req, res) => {
  try {
    const paragraphs = (req.body?.paragraphs || {}) as Record<string, string>;
    const tables = (req.body?.tables || {}) as Record<string, string>;
    const result = exportReport(req.params.country, paragraphs, tables);
    res.json(result);
  } catch (err) {
    res.status(400).json({ error: err instanceof Error ? err.message : String(err) });
  }
});
