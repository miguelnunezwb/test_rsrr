export type CitationRow = {
  citation_id: string;
  section_id?: string | null;
};

export function citationsInSection<T extends CitationRow>(
  rows: T[],
  sectionId?: string | null,
): T[] {
  if (!sectionId) return rows;
  return rows.filter((row) => !row.section_id || row.section_id === sectionId);
}

export function lookupCitation<T extends CitationRow>(
  rows: T[],
  citationId: string,
  sectionId?: string | null,
): T | undefined {
  const scoped = citationsInSection(rows, sectionId);
  const matches = scoped.filter((row) => row.citation_id === citationId);
  if (sectionId) {
    return matches.find((row) => row.section_id === sectionId) || matches[0];
  }
  if (matches.length === 1) return matches[0];
  return undefined;
}
