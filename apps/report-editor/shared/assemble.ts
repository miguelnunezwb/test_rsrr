import { collectCitationIds } from "./markdownCitations.ts";

export type SpecParagraph = { id: string; order?: number; purpose?: string };
export type SpecTable = {
  id: string;
  position?: string;
  title?: string;
};
export type SpecSubSection = {
  id: string;
  order?: number;
  sub_section_question?: string;
  paragraphs?: SpecParagraph[];
  tables?: SpecTable[];
};
export type SectionSpec = {
  section_id: string;
  title: string;
  yaml_format_version?: string;
  step_number?: number;
  sub_sections?: SpecSubSection[];
};

export type EditParagraph = { paragraph_id: string; markdown: string };
export type EditTable = {
  table_id: string;
  title?: string;
  position?: string;
  markdown?: string;
  used_citation_ids?: string[];
};
export type EditSubSection = {
  sub_section_id: string;
  paragraphs?: EditParagraph[];
  tables?: EditTable[];
  used_citation_ids?: string[];
};
export type EditArtifact = {
  artifact_version?: string;
  country?: string;
  section_id: string;
  section_title?: string;
  sub_sections: EditSubSection[];
  used_citation_ids?: string[];
};

export type StoredSection = {
  section_id: string;
  title: string;
  sub_sections: Array<{
    paragraphs: Array<{ paragraph_id: string }>;
    tables: Array<{ table_id: string; title: string; position: string }>;
  }>;
};

export function assembleReportMarkdown(
  sections: StoredSection[],
  paragraphMarkdown: Record<string, string>,
  tableMarkdown: Record<string, string>,
): string {
  const parts: string[] = [];
  for (const section of sections) {
    parts.push(`## ${section.section_id} ${section.title}`);
    for (const sub of section.sub_sections) {
      const emitted = new Set<string>();
      for (const para of sub.paragraphs) {
        const md = (paragraphMarkdown[para.paragraph_id] || "").trim();
        if (md) parts.push(md);
        for (const table of sub.tables) {
          if (table.position === `after_paragraph:${para.paragraph_id}`) {
            const body = (tableMarkdown[table.table_id] || "").trim();
            if (table.title) parts.push(`**${table.title}**`);
            if (body) parts.push(body);
            emitted.add(table.table_id);
          }
        }
      }
      for (const table of sub.tables) {
        if (emitted.has(table.table_id)) continue;
        const body = (tableMarkdown[table.table_id] || "").trim();
        if (table.title) parts.push(`**${table.title}**`);
        if (body) parts.push(body);
      }
    }
  }
  return `${parts.join("\n\n")}\n`;
}

export function assembleBody(
  spec: SectionSpec,
  editArt: EditArtifact,
): string {
  const subLookup = new Map(
    (editArt.sub_sections || []).map((s) => [s.sub_section_id, s]),
  );
  const parts: string[] = [];
  for (const sub of spec.sub_sections || []) {
    const subArt = subLookup.get(sub.id);
    if (!subArt) {
      throw new Error(
        `Section ${spec.section_id}: editing artifact missing sub_section ${sub.id}`,
      );
    }
    const paraLookup = new Map(
      (subArt.paragraphs || []).map((p) => [p.paragraph_id, p.markdown || ""]),
    );
    const tableLookup = new Map(
      (subArt.tables || []).map((t) => [t.table_id, t]),
    );
    const emitted = new Set<string>();
    for (const para of sub.paragraphs || []) {
      if (!paraLookup.has(para.id)) {
        throw new Error(
          `Section ${spec.section_id}: editing artifact missing paragraph ${para.id}`,
        );
      }
      const md = (paraLookup.get(para.id) || "").trim();
      if (md) parts.push(md);
      for (const table of sub.tables || []) {
        if (
          table.position === `after_paragraph:${para.id}` &&
          tableLookup.has(table.id)
        ) {
          const t = tableLookup.get(table.id)!;
          if (t.title) parts.push(`**${t.title}**`);
          if ((t.markdown || "").trim()) parts.push(t.markdown!.trim());
          emitted.add(table.id);
        }
      }
    }
    for (const [tid, t] of tableLookup) {
      if (emitted.has(tid)) continue;
      if (t.title) parts.push(`**${t.title}**`);
      if ((t.markdown || "").trim()) parts.push(t.markdown!.trim());
    }
  }
  return parts.join("\n\n");
}

export function rebuildUsedCitationIds(markdownByParagraph: string[]): string[] {
  const ids: string[] = [];
  const seen = new Set<string>();
  for (const md of markdownByParagraph) {
    for (const id of collectCitationIds(md)) {
      if (id.startsWith("web-")) continue;
      if (!seen.has(id)) {
        seen.add(id);
        ids.push(id);
      }
    }
  }
  return ids;
}

export function buildEditArtifact(opts: {
  country: string;
  spec: SectionSpec;
  paragraphs: Map<string, string>;
  tables: EditTable[];
}): EditArtifact {
  const sub_sections: EditSubSection[] = [];
  const topIds: string[] = [];
  for (const sub of opts.spec.sub_sections || []) {
    const paragraphs: EditParagraph[] = (sub.paragraphs || []).map((p) => ({
      paragraph_id: p.id,
      markdown: opts.paragraphs.get(p.id) || "",
    }));
    const tables = opts.tables.filter((t) =>
      (sub.tables || []).some((st) => st.id === t.table_id),
    );
    const used = rebuildUsedCitationIds(paragraphs.map((p) => p.markdown));
    topIds.push(...used);
    sub_sections.push({
      sub_section_id: sub.id,
      paragraphs,
      tables,
      used_citation_ids: used,
    });
  }
  return {
    artifact_version: opts.spec.yaml_format_version || "3.0-nov2026",
    country: opts.country,
    section_id: opts.spec.section_id,
    section_title: opts.spec.title,
    sub_sections,
    used_citation_ids: rebuildUsedCitationIds(
      sub_sections.flatMap((s) => (s.paragraphs || []).map((p) => p.markdown)),
    ),
  };
}
