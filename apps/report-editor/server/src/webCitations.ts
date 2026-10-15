import { db } from "./db.ts";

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

export function nextWebIds(sectionId: string, count: number): string[] {
  if (count <= 0) return [];
  const rows = db
    .prepare(
      `SELECT citation_id FROM citations WHERE section_id = ? AND citation_id LIKE 'web-%'`,
    )
    .all(sectionId) as Array<{ citation_id: string }>;
  let max = 0;
  for (const row of rows) {
    max = Math.max(max, webNumber(row.citation_id));
  }
  const pending = db
    .prepare(
      `SELECT citations_json FROM proposals WHERE status = 'pending' AND citations_json IS NOT NULL`,
    )
    .all() as Array<{ citations_json: string }>;
  for (const item of pending) {
    try {
      const list = JSON.parse(item.citations_json) as WebCitationDraft[];
      for (const cite of list) {
        if (cite.section_id !== sectionId) continue;
        max = Math.max(max, webNumber(cite.citation_id));
      }
    } catch {
      continue;
    }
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
): WebCitationDraft[] {
  const unique: ChatSource[] = [];
  const seen = new Set<string>();
  for (const source of [...sources, ...urlsFromText(excerpt)]) {
    const url = (source.url || "").trim();
    if (!url || seen.has(url)) continue;
    seen.add(url);
    unique.push(source);
  }
  const ids = nextWebIds(sectionId, unique.length);
  const clip = excerpt.trim().slice(0, 400) || null;
  return unique.map((source, i) => ({
    citation_id: ids[i],
    section_id: sectionId,
    document_title: source.title || source.url,
    source_location: source.url,
    original_excerpt: source.excerpt?.trim() || clip,
  }));
}

export function insertWebCitations(rows: WebCitationDraft[]): WebCitationDraft[] {
  const insert = db.prepare(
    `INSERT OR IGNORE INTO citations
      (citation_id, section_id, fact_id, chunk_id, document_title, source_location, original_excerpt)
     VALUES (?, ?, NULL, NULL, ?, ?, ?)`,
  );
  for (const row of rows) {
    insert.run(
      row.citation_id,
      row.section_id,
      row.document_title,
      row.source_location,
      row.original_excerpt,
    );
  }
  return rows;
}
