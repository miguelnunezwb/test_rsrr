import fs from "node:fs";
import path from "node:path";
import { parse as parseYaml } from "yaml";
import { humanizeId } from "../../../shared/headings.ts";
import type { SectionSpec } from "../../../shared/assemble.ts";
import { db, resetReportData } from "../db.ts";
import {
  REPO_ROOT,
  sectionSpecPath,
  silverPath,
} from "../paths.ts";
import { seedRunVersion } from "../versions.ts";

type SilverEdit = {
  artifact_version?: string;
  country: string;
  section_id: string;
  section_title?: string;
  sub_sections: Array<{
    sub_section_id: string;
    paragraphs?: Array<{ paragraph_id: string; markdown?: string }>;
    tables?: Array<{
      table_id: string;
      title?: string;
      position?: string;
      markdown?: string;
    }>;
  }>;
};

type CoverageArt = {
  items?: Array<{
    sub_section_id: string;
    question_coverage?: Array<Record<string, unknown>>;
    paragraph_summaries?: Array<Record<string, unknown>>;
    _meta?: { call_ts_end?: string };
  }>;
};

type CitationArt = {
  citations?: Array<{
    citation_id: string;
    fact_id?: string;
    chunk_id?: string;
    document_title?: string;
    source_location?: string;
    original_excerpt?: string;
  }>;
};

const SECTIONS = [
  { stem: "3_1", fs: "3_1", order: 1 },
  { stem: "3_2", fs: "3_2", order: 2 },
] as const;

function readJson<T>(filePath: string, label: string): T {
  if (!fs.existsSync(filePath)) {
    throw new Error(
      `Missing ${label}: ${filePath}. Download the reporting run folder from gold_artifacts/reporting/.`,
    );
  }
  return JSON.parse(fs.readFileSync(filePath, "utf8")) as T;
}

function loadYaml(stem: string): SectionSpec {
  const text = fs.readFileSync(sectionSpecPath(stem), "utf8");
  return parseYaml(text) as SectionSpec;
}

export function importNigerReport(country = "NE"): { reportId: string } {
  const edits: Record<string, SilverEdit> = {};
  for (const sec of SECTIONS) {
    edits[sec.fs] = readJson<SilverEdit>(
      silverPath("editing", country, sec.fs),
      `${country} ${sec.fs} editing JSON`,
    );
  }

  resetReportData();
  const reportId = country;
  const firstSpec = loadYaml(SECTIONS[0].stem);
  const specVersion =
    firstSpec.yaml_format_version ||
    edits[SECTIONS[0].fs].artifact_version ||
    "3.0-nov2026";
  db.prepare(
    `INSERT INTO reports (id, country_code, title, spec_version) VALUES (?, ?, ?, ?)`,
  ).run(reportId, country, "Niger School Infrastructure Report", specVersion);

  const insertSection = db.prepare(
    `INSERT INTO sections (id, report_id, section_id, title, spec_stem, sort_order)
     VALUES (?, ?, ?, ?, ?, ?)`,
  );
  const insertSub = db.prepare(
    `INSERT INTO sub_sections (id, section_pk, sub_section_id, heading, question, sort_order)
     VALUES (?, ?, ?, ?, ?, ?)`,
  );
  const insertPara = db.prepare(
    `INSERT INTO paragraphs (id, sub_section_pk, section_id, sub_section_id, paragraph_id, purpose, original_markdown, coverage_generated_at, sort_order)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
  );
  const insertTable = db.prepare(
    `INSERT INTO tables (id, sub_section_pk, table_id, position, title, markdown, sort_order)
     VALUES (?, ?, ?, ?, ?, ?, ?)`,
  );
  const insertCite = db.prepare(
    `INSERT INTO citations (citation_id, section_id, fact_id, chunk_id, document_title, source_location, original_excerpt)
     VALUES (?, ?, ?, ?, ?, ?, ?)`,
  );
  const insertQ = db.prepare(
    `INSERT INTO coverage_questions (paragraph_id, sub_section_id, paragraph_question, coverage_score, coverage_label, supported_information, missing_information, suggested_additional_information, coverage_explanation, usable_fact_ids)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
  );
  const insertSum = db.prepare(
    `INSERT INTO coverage_summaries (paragraph_id, sub_section_id, paragraph_coverage_score, paragraph_coverage_label, paragraph_coverage_explanation)
     VALUES (?, ?, ?, ?, ?)`,
  );

  db.exec("BEGIN");
  try {
    for (const sec of SECTIONS) {
      const spec = loadYaml(sec.stem);
      const edit = edits[sec.fs];
      const sectionPk = `${country}:${spec.section_id}`;
      insertSection.run(
        sectionPk,
        reportId,
        spec.section_id,
        spec.title,
        sec.stem,
        sec.order,
      );

      const editSubs = new Map(
        (edit.sub_sections || []).map((s) => [s.sub_section_id, s]),
      );

      let coverage: CoverageArt = {};
      try {
        coverage = readJson<CoverageArt>(
          silverPath("coverage", country, sec.fs),
          `${country} ${sec.fs} coverage JSON`,
        );
      } catch (err) {
        console.warn(String(err));
      }
      const coverageBySub = new Map(
        (coverage.items || []).map((item) => [item.sub_section_id, item]),
      );
      const generatedAt =
        coverage.items?.find((i) => i._meta?.call_ts_end)?._meta?.call_ts_end ||
        null;

      let citations: CitationArt = { citations: [] };
      try {
        citations = readJson<CitationArt>(
          silverPath("citations", country, sec.fs),
          `${country} ${sec.fs} citations JSON`,
        );
      } catch (err) {
        console.warn(String(err));
      }
      for (const c of citations.citations || []) {
        insertCite.run(
          c.citation_id,
          spec.section_id,
          c.fact_id ?? null,
          c.chunk_id ?? null,
          c.document_title ?? null,
          c.source_location ?? null,
          c.original_excerpt ?? null,
        );
      }

      for (const [subIndex, sub] of (spec.sub_sections || []).entries()) {
        const subPk = `${sectionPk}:${sub.id}`;
        insertSub.run(
          subPk,
          sectionPk,
          sub.id,
          humanizeId(sub.id),
          (sub.sub_section_question || "").replace(/\s+/g, " ").trim(),
          sub.order ?? subIndex + 1,
        );
        const editSub = editSubs.get(sub.id);
        const paraLookup = new Map(
          (editSub?.paragraphs || []).map((p) => [p.paragraph_id, p.markdown || ""]),
        );
        const tableLookup = new Map(
          (editSub?.tables || []).map((t) => [t.table_id, t]),
        );
        const covItem = coverageBySub.get(sub.id);

        for (const [pIndex, para] of (sub.paragraphs || []).entries()) {
          insertPara.run(
            `${spec.section_id}:${para.id}`,
            subPk,
            spec.section_id,
            sub.id,
            para.id,
            (para.purpose || "").replace(/\s+/g, " ").trim(),
            paraLookup.get(para.id) || "",
            generatedAt,
            para.order ?? pIndex + 1,
          );
        }
        for (const [tIndex, table] of (sub.tables || []).entries()) {
          const t = tableLookup.get(table.id);
          insertTable.run(
            `${spec.section_id}:${table.id}`,
            subPk,
            table.id,
            table.position || t?.position || "",
            t?.title || table.title || table.id,
            t?.markdown || "",
            tIndex + 1,
          );
        }

        for (const q of covItem?.question_coverage || []) {
          insertQ.run(
            String(q.paragraph_id || ""),
            sub.id,
            String(q.paragraph_question || ""),
            q.coverage_score ?? null,
            q.coverage_label ?? null,
            JSON.stringify(q.supported_information || []),
            JSON.stringify(q.missing_information || []),
            JSON.stringify(q.suggested_additional_information || []),
            q.coverage_explanation ?? null,
            JSON.stringify(q.usable_fact_ids || []),
          );
        }
        for (const s of covItem?.paragraph_summaries || []) {
          insertSum.run(
            String(s.paragraph_id || ""),
            sub.id,
            s.paragraph_coverage_score ?? null,
            s.paragraph_coverage_label ?? null,
            s.paragraph_coverage_explanation ?? null,
          );
        }
      }
    }
    db.exec("COMMIT");
  } catch (err) {
    db.exec("ROLLBACK");
    throw err;
  }
  seedRunVersion(db, reportId, country);
  return { reportId };
}

export function reportExists(country = "NE"): boolean {
  const row = db.prepare(`SELECT id FROM reports WHERE id = ?`).get(country);
  return Boolean(row);
}

export function maybeImport(country = "NE"): void {
  if (reportExists(country)) return;
  console.log(`Importing ${country} report from ${path.relative(REPO_ROOT, silverPath("editing", country, "3_1"))}`);
  importNigerReport(country);
}
