import fs from "node:fs";
import path from "node:path";
import { parse as parseYaml } from "yaml";
import {
  assembleBody,
  buildEditArtifact,
  type SectionSpec,
} from "../../shared/assemble.ts";
import {
  collectCitationIds,
  findMalformedCitations,
} from "../../shared/markdownCitations.ts";
import { db } from "./db.ts";
import { EXPORT_DIR, sectionSpecPath } from "./paths.ts";

type TableRow = {
  table_id: string;
  title: string;
  position: string;
  markdown: string;
  spec_stem: string;
  section_id: string;
};

export function exportReport(
  country: string,
  paragraphMarkdown: Record<string, string>,
  tableMarkdown: Record<string, string> = {},
): { files: string[] } {
  fs.mkdirSync(EXPORT_DIR, { recursive: true });
  const sections = db
    .prepare(
      `SELECT section_id, title, spec_stem FROM sections WHERE report_id = ? ORDER BY sort_order`,
    )
    .all(country) as Array<{ section_id: string; title: string; spec_stem: string }>;
  if (!sections.length) {
    throw new Error(`No imported report for ${country}. Run npm run import:ne.`);
  }

  const files: string[] = [];
  for (const section of sections) {
    const spec = parseYaml(
      fs.readFileSync(sectionSpecPath(section.spec_stem), "utf8"),
    ) as SectionSpec;
    const tables = db
      .prepare(
        `SELECT t.table_id, t.title, t.position, t.markdown
         FROM tables t
         JOIN sub_sections s ON s.id = t.sub_section_pk
         JOIN sections sec ON sec.id = s.section_pk
         WHERE sec.section_id = ?
         ORDER BY t.sort_order`,
      )
      .all(section.section_id) as TableRow[];

    const paraIds: string[] = [];
    for (const sub of spec.sub_sections || []) {
      for (const p of sub.paragraphs || []) paraIds.push(p.id);
    }
    for (const pid of paraIds) {
      const md = paragraphMarkdown[pid] || "";
      const bad = findMalformedCitations(md);
      if (bad.length) {
        throw new Error(`Malformed citation in ${pid}: ${bad.join(", ")}`);
      }
    }

    const registryIds = new Set(
      (
        db
          .prepare(`SELECT citation_id FROM citations WHERE section_id = ?`)
          .all(section.section_id) as Array<{ citation_id: string }>
      ).map((r) => r.citation_id),
    );
    for (const pid of paraIds) {
      for (const id of collectCitationIds(paragraphMarkdown[pid] || "")) {
        if (id.startsWith("citation-") && !registryIds.has(id)) {
          throw new Error(`Unknown citation ${id} in paragraph ${pid}`);
        }
      }
    }

    const paraMap = new Map(
      paraIds.map((id) => [id, paragraphMarkdown[id] || ""]),
    );
    const artifact = buildEditArtifact({
      country,
      spec,
      paragraphs: paraMap,
      tables: tables.map((t) => {
        const markdown = tableMarkdown[t.table_id] ?? t.markdown;
        const bad = findMalformedCitations(markdown);
        if (bad.length) {
          throw new Error(`Malformed citation in ${t.table_id}: ${bad.join(", ")}`);
        }
        for (const id of collectCitationIds(markdown)) {
          if (id.startsWith("citation-") && !registryIds.has(id)) {
            throw new Error(`Unknown citation ${id} in table ${t.table_id}`);
          }
        }
        return {
          table_id: t.table_id,
          title: t.title,
          position: t.position,
          markdown,
          used_citation_ids: collectCitationIds(markdown).filter((id) =>
            id.startsWith("citation-"),
          ),
        };
      }),
    });
    const body = assembleBody(spec, artifact);
    const fsId = section.section_id.replace(".", "_");
    const jsonPath = path.join(EXPORT_DIR, `${country}_${fsId}_edit.json`);
    const mdPath = path.join(EXPORT_DIR, `${country}_${fsId}.md`);
    fs.writeFileSync(jsonPath, JSON.stringify(artifact, null, 2));
    fs.writeFileSync(
      mdPath,
      `## ${section.section_id} ${section.title}\n\n${body}\n`,
    );
    files.push(jsonPath, mdPath);
  }
  return { files };
}
