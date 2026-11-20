import { Router } from "express";
import { userFromRequest } from "../auth.ts";
import { getDraft, upsertDraft } from "../drafts.ts";
import {
  assertKnownCitations,
  buildMarkdown,
  loadStoredSections,
} from "../export.ts";
import { createDatabricksLlm } from "../llmDatabricks.ts";
import { all, one } from "../pg.ts";
import { itemSpecYamlFromStem } from "../specLookup.ts";
import { getVersion, listVersions, saveVersion } from "../versions.ts";

const llm = createDatabricksLlm();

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
    webSearchConfigured: false,
    user: null,
  });
});

reportsRouter.get("/api/me", (req, res) => {
  res.json(userFromRequest(req));
});

reportsRouter.get("/api/reports", async (_req, res) => {
  const rows = await all<{
    id: string;
    country_code: string;
    title: string;
    spec_version: string;
  }>(`SELECT id, country_code, title, spec_version FROM editor.reports ORDER BY id`);
  res.json({ reports: rows });
});

reportsRouter.get("/api/reports/:country", async (req, res) => {
  const country = req.params.country;
  const user = userFromRequest(req);
  const report = await one<{
    id: string;
    country_code: string;
    title: string;
    spec_version: string;
  }>(`SELECT * FROM editor.reports WHERE id = $1`, [country]);
  if (!report) {
    res.status(404).json({
      error: `Report ${country} is not imported. Run notebook 09b.`,
    });
    return;
  }
  const sections = await all<{
    id: string;
    section_id: string;
    title: string;
    spec_stem: string;
  }>(
    `SELECT * FROM editor.sections WHERE report_id = $1 ORDER BY sort_order`,
    [country],
  );
  const researchRows = await all<{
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
     FROM editor.research_notes ORDER BY created_at DESC`,
  );
  const researchByParagraph = new Map<string, typeof researchRows>();
  for (const row of researchRows) {
    const list = researchByParagraph.get(row.paragraph_id) || [];
    list.push(row);
    researchByParagraph.set(row.paragraph_id, list);
  }
  const latestRun = await one<{ run_id: string }>(
    `SELECT run_id FROM editor.report_runs WHERE report_id = $1
     ORDER BY imported_at DESC LIMIT 1`,
    [country],
  );
  const sourcesRow = latestRun
    ? await one<{ sources_json: unknown }>(
        `SELECT sources_json FROM editor.sources WHERE report_id = $1 AND run_id = $2`,
        [country, latestRun.run_id],
      )
    : undefined;
  const citations = await all<Record<string, unknown>>(
    `SELECT citation_id, section_id, fact_id, chunk_id, document_title, source_location, original_excerpt
     FROM editor.citations WHERE report_id = $1`,
    [country],
  );

  const payloadSections = [];
  for (const section of sections) {
    const subs = await all<{
      id: string;
      sub_section_id: string;
      heading: string;
      question: string;
    }>(
      `SELECT * FROM editor.sub_sections WHERE section_pk = $1 ORDER BY sort_order`,
      [section.id],
    );
    const subPayloads = [];
    for (const sub of subs) {
      const paragraphs = await all<{
        paragraph_id: string;
        purpose: string;
        original_markdown: string;
        coverage_generated_at: string | null;
        section_id: string;
        sub_section_id: string;
        spec_yaml: string | null;
      }>(
        `SELECT * FROM editor.paragraphs WHERE sub_section_pk = $1 ORDER BY sort_order`,
        [sub.id],
      );
      const tables = await all<{
        table_id: string;
        position: string;
        title: string;
        markdown: string;
        spec_yaml: string | null;
      }>(
        `SELECT * FROM editor.tables WHERE sub_section_pk = $1 ORDER BY sort_order`,
        [sub.id],
      );
      subPayloads.push({
        sub_section_id: sub.sub_section_id,
        heading: sub.heading,
        question: sub.question,
        paragraphs: await Promise.all(
          paragraphs.map(async (p) => {
            const summary = await one<{
              paragraph_coverage_score: number;
              paragraph_coverage_label: string;
              paragraph_coverage_explanation: string;
            }>(
              `SELECT * FROM editor.coverage_summaries
               WHERE report_id = $1 AND paragraph_id = $2 AND sub_section_id = $3`,
              [country, p.paragraph_id, p.sub_section_id],
            );
            const questions = await all<{
              paragraph_question: string;
              coverage_score: number;
              coverage_label: string;
              supported_information: string;
              missing_information: string;
              suggested_additional_information: string;
              coverage_explanation: string;
              usable_fact_ids: string;
            }>(
              `SELECT * FROM editor.coverage_questions
               WHERE report_id = $1 AND paragraph_id = $2 AND sub_section_id = $3`,
              [country, p.paragraph_id, p.sub_section_id],
            );
            const usable = questions.flatMap((q) =>
              parseJson<string[]>(q.usable_fact_ids, []),
            );
            const sources =
              usable.length === 0
                ? []
                : await all<Record<string, unknown>>(
                    `SELECT * FROM editor.citations
                     WHERE report_id = $1 AND section_id = $2 AND fact_id = ANY($3::text[])`,
                    [country, p.section_id, usable],
                  );
            return {
              paragraph_id: p.paragraph_id,
              purpose: p.purpose,
              original_markdown: p.original_markdown,
              spec_yaml:
                p.spec_yaml ||
                itemSpecYamlFromStem(section.spec_stem, "paragraph", p.paragraph_id),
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
                missing_information: parseJson<string[]>(q.missing_information, []),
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
                  created_at:
                    row.created_at instanceof Date
                      ? row.created_at.toISOString()
                      : String(row.created_at),
                }),
              ),
            };
          }),
        ),
        tables: tables.map((t) => ({
          table_id: t.table_id,
          position: t.position,
          title: t.title,
          markdown: t.markdown,
          spec_yaml:
            t.spec_yaml ||
            itemSpecYamlFromStem(section.spec_stem, "table", t.table_id),
        })),
      });
    }
    payloadSections.push({
      section_id: section.section_id,
      title: section.title,
      spec_stem: section.spec_stem,
      sub_sections: subPayloads,
    });
  }

  res.json({
    report,
    user,
    aiConfigured: llm.configured,
    webSearchConfigured: false,
    versions: await listVersions(country),
    draft: await getDraft(country, user.userId),
    sources: sourcesRow?.sources_json || { steps: [] },
    citations,
    sections: payloadSections,
  });
});

reportsRouter.get("/api/reports/:country/versions/:id", async (req, res) => {
  const version = await getVersion(req.params.country, req.params.id);
  if (!version) {
    res.status(404).json({ error: "Version not found." });
    return;
  }
  res.json(version);
});

reportsRouter.post("/api/reports/:country/versions", async (req, res) => {
  try {
    const report = await one<{ id: string }>(
      `SELECT id FROM editor.reports WHERE id = $1`,
      [req.params.country],
    );
    if (!report) {
      res.status(404).json({
        error: `Report ${req.params.country} is not imported. Run notebook 09b.`,
      });
      return;
    }
    const user = userFromRequest(req);
    const paragraphs = (req.body?.paragraphs || {}) as Record<string, string>;
    const tables = (req.body?.tables || {}) as Record<string, string>;
    const copyFrom = req.body?.copyCommentsFrom
      ? String(req.body.copyCommentsFrom)
      : null;
    const version = await saveVersion({
      reportId: req.params.country,
      source: "user",
      paragraphs,
      tables,
      ownerUserId: user.userId,
      ownerEmail: user.email,
      copyCommentsFrom: copyFrom,
    });
    await upsertDraft({
      reportId: req.params.country,
      userId: user.userId,
      email: user.email,
      paragraphs,
      tables,
      loadedVersionId: version.id,
    });
    res.json(version);
  } catch (err) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

reportsRouter.post("/api/reports/:country/draft", async (req, res) => {
  const report = await one<{ id: string }>(
    `SELECT id FROM editor.reports WHERE id = $1`,
    [req.params.country],
  );
  if (!report) {
    res.status(404).json({ error: `Report ${req.params.country} is not imported.` });
    return;
  }
  const user = userFromRequest(req);
  const paragraphs = (req.body?.paragraphs || {}) as Record<string, string>;
  const tables = (req.body?.tables || {}) as Record<string, string>;
  await upsertDraft({
    reportId: req.params.country,
    userId: user.userId,
    email: user.email,
    paragraphs,
    tables,
    loadedVersionId: req.body?.loadedVersionId
      ? String(req.body.loadedVersionId)
      : null,
  });
  res.json({ ok: true });
});

reportsRouter.post("/api/reports/:country/export", async (req, res) => {
  try {
    const paragraphs = (req.body?.paragraphs || {}) as Record<string, string>;
    const tables = (req.body?.tables || {}) as Record<string, string>;
    await assertKnownCitations(req.params.country, paragraphs, tables);
    const sections = await loadStoredSections(req.params.country);
    const markdown = buildMarkdown(sections, paragraphs, tables);
    const filename = `${req.params.country}_report.md`;
    res.setHeader("Content-Type", "text/markdown; charset=utf-8");
    res.setHeader("Content-Disposition", `attachment; filename="${filename}"`);
    res.send(markdown);
  } catch (err) {
    res.status(400).json({ error: err instanceof Error ? err.message : String(err) });
  }
});
