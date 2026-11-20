import { assembleReportMarkdown, type StoredSection } from "../../shared/assemble.ts";
import {
  collectCitationIds,
  findMalformedCitations,
} from "../../shared/markdownCitations.ts";
import { all } from "./pg.ts";

type SectionRow = StoredSection & { spec_stem?: string };

export function buildMarkdown(
  sections: StoredSection[],
  paragraphMarkdown: Record<string, string>,
  tableMarkdown: Record<string, string>,
): string {
  for (const [id, md] of Object.entries(paragraphMarkdown)) {
    const bad = findMalformedCitations(md || "");
    if (bad.length) {
      throw new Error(`Malformed citation in ${id}: ${bad.join(", ")}`);
    }
  }
  for (const [id, md] of Object.entries(tableMarkdown)) {
    const bad = findMalformedCitations(md || "");
    if (bad.length) {
      throw new Error(`Malformed citation in ${id}: ${bad.join(", ")}`);
    }
  }
  return assembleReportMarkdown(sections, paragraphMarkdown, tableMarkdown);
}

export async function loadStoredSections(reportId: string): Promise<SectionRow[]> {
  const sections = await all<{
    id: string;
    section_id: string;
    title: string;
    spec_stem: string;
  }>(
    `SELECT id, section_id, title, spec_stem
     FROM editor.sections WHERE report_id = $1 ORDER BY sort_order`,
    [reportId],
  );
  const out: SectionRow[] = [];
  for (const section of sections) {
    const subs = await all<{
      id: string;
      sub_section_id: string;
      heading: string;
      question: string;
    }>(
      `SELECT id, sub_section_id, heading, question
       FROM editor.sub_sections WHERE section_pk = $1 ORDER BY sort_order`,
      [section.id],
    );
    const sub_sections = [];
    for (const sub of subs) {
      const paragraphs = await all<{ paragraph_id: string }>(
        `SELECT paragraph_id FROM editor.paragraphs
         WHERE sub_section_pk = $1 ORDER BY sort_order`,
        [sub.id],
      );
      const tables = await all<{
        table_id: string;
        title: string;
        position: string;
      }>(
        `SELECT table_id, title, position FROM editor.tables
         WHERE sub_section_pk = $1 ORDER BY sort_order`,
        [sub.id],
      );
      sub_sections.push({ paragraphs, tables });
    }
    out.push({
      section_id: section.section_id,
      title: section.title,
      spec_stem: section.spec_stem,
      sub_sections,
    });
  }
  return out;
}

export async function citationIdsForReport(reportId: string): Promise<Set<string>> {
  const rows = await all<{ citation_id: string }>(
    `SELECT citation_id FROM editor.citations WHERE report_id = $1`,
    [reportId],
  );
  return new Set(rows.map((row) => row.citation_id));
}

export async function assertKnownCitations(
  reportId: string,
  paragraphMarkdown: Record<string, string>,
  tableMarkdown: Record<string, string>,
): Promise<void> {
  const registryIds = await citationIdsForReport(reportId);
  for (const [id, md] of Object.entries({ ...paragraphMarkdown, ...tableMarkdown })) {
    for (const cite of collectCitationIds(md || "")) {
      if (cite.startsWith("citation-") && !registryIds.has(cite)) {
        throw new Error(`Unknown citation ${cite} in ${id}`);
      }
    }
  }
}
