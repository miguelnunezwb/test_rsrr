import { all, exec } from "./pg.ts";

export type WebCitationDraft = {
  citation_id: string;
  section_id: string;
  document_title: string;
  source_location: string;
  original_excerpt: string | null;
};

export type ChatSource = {
  title: string;
  url: string;
  excerpt?: string;
};

function webNumber(citationId: string): number {
  const match = citationId.match(/^web-(\d{3})$/);
  return match ? Number.parseInt(match[1], 10) : 0;
}

export function nextWebIdsFromExisting(
  existing: string[],
  count: number,
): string[] {
  if (count <= 0) return [];
  let max = 0;
  for (const id of existing) {
    max = Math.max(max, webNumber(id));
  }
  return Array.from({ length: count }, (_, i) => {
    return `web-${String(max + i + 1).padStart(3, "0")}`;
  });
}

export function urlsFromText(text: string): ChatSource[] {
  const sources: ChatSource[] = [];
  const seen = new Set<string>();
  const md = [...text.matchAll(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g)];
  for (const match of md) {
    const url = match[2].replace(/[.,;]+$/, "");
    if (!url || seen.has(url)) continue;
    seen.add(url);
    sources.push({ title: match[1], url });
  }
  const bare = [...text.matchAll(/https?:\/\/[^\s)\]>"]+/g)];
  for (const match of bare) {
    const url = match[0].replace(/[.,;]+$/, "");
    if (!url || seen.has(url)) continue;
    seen.add(url);
    sources.push({ title: url, url });
  }
  return sources;
}

export function draftsFromSources(
  sectionId: string,
  sources: ChatSource[],
  excerpt: string,
  existingIds: string[] = [],
): WebCitationDraft[] {
  const unique: ChatSource[] = [];
  const seen = new Set<string>();
  for (const source of [...sources, ...urlsFromText(excerpt)]) {
    const url = (source.url || "").trim();
    if (!url || seen.has(url)) continue;
    seen.add(url);
    unique.push(source);
  }
  const ids = nextWebIdsFromExisting(existingIds, unique.length);
  const clip = excerpt.trim().slice(0, 400) || null;
  return unique.map((source, i) => ({
    citation_id: ids[i],
    section_id: sectionId,
    document_title: source.title || source.url,
    source_location: source.url,
    original_excerpt: source.excerpt?.trim() || clip,
  }));
}

export async function existingWebIds(sectionId: string): Promise<string[]> {
  const rows = await all<{ citation_id: string }>(
    `SELECT citation_id FROM editor.citations
     WHERE section_id = $1 AND citation_id LIKE 'web-%'`,
    [sectionId],
  );
  return rows.map((row) => row.citation_id);
}

export async function insertWebCitations(
  reportId: string,
  rows: WebCitationDraft[],
): Promise<WebCitationDraft[]> {
  for (const row of rows) {
    await exec(
      `INSERT INTO editor.citations
         (report_id, citation_id, section_id, fact_id, chunk_id,
          document_title, source_location, original_excerpt)
       VALUES ($1, $2, $3, NULL, NULL, $4, $5, $6)
       ON CONFLICT (report_id, citation_id, section_id) DO NOTHING`,
      [
        reportId,
        row.citation_id,
        row.section_id,
        row.document_title,
        row.source_location,
        row.original_excerpt,
      ],
    );
  }
  return rows;
}
