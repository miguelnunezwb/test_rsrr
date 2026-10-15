export const CIT_RE = /\[\^(citation-\d{3})\]/g;
export const WEB_RE = /\[\^(web-\d{3})\]/g;
export const ANY_CITE_RE = /\[\^((?:citation|web)-\d{3})\]/g;
export const MALFORMED_RE = /\[\^(citation|web)-(?!\d{3}\])([^\]]*)\]/g;

export type InlineToken =
  | { type: "text"; text: string; bold: boolean }
  | { type: "citation"; citationId: string; kind: "citation" | "web" };

export function citationNumber(citationId: string): number {
  const match = citationId.match(/(\d{3})$/);
  return match ? Number.parseInt(match[1], 10) : 0;
}

export function citationKind(citationId: string): "citation" | "web" {
  return citationId.startsWith("web-") ? "web" : "citation";
}

export function collectCitationIds(markdown: string): string[] {
  const ids: string[] = [];
  const seen = new Set<string>();
  const re = new RegExp(ANY_CITE_RE.source, "g");
  for (const match of markdown.matchAll(re)) {
    const id = match[1];
    if (!seen.has(id)) {
      seen.add(id);
      ids.push(id);
    }
  }
  return ids;
}

export function findMalformedCitations(markdown: string): string[] {
  return [...markdown.matchAll(new RegExp(MALFORMED_RE.source, "g"))].map(
    (m) => m[0],
  );
}

export function parseReportMarkdown(markdown: string): InlineToken[] {
  const tokens: InlineToken[] = [];
  const combined =
    /(\*\*(.+?)\*\*)|(\[\^((?:citation|web)-\d{3})\])/g;
  let last = 0;
  let match: RegExpExecArray | null;
  while ((match = combined.exec(markdown)) !== null) {
    if (match.index > last) {
      pushText(tokens, markdown.slice(last, match.index), false);
    }
    if (match[1]) {
      const inner = match[2];
      const innerTokens = parseReportMarkdown(inner);
      if (innerTokens.length === 0) {
        pushText(tokens, inner, true);
      } else {
        for (const token of innerTokens) {
          if (token.type === "text") {
            tokens.push({ type: "text", text: token.text, bold: true });
          } else {
            tokens.push(token);
          }
        }
      }
    } else if (match[3]) {
      const id = match[4];
      tokens.push({
        type: "citation",
        citationId: id,
        kind: citationKind(id),
      });
    }
    last = match.index + match[0].length;
  }
  if (last < markdown.length) {
    pushText(tokens, markdown.slice(last), false);
  }
  return tokens;
}

function pushText(tokens: InlineToken[], text: string, bold: boolean): void {
  if (!text) return;
  tokens.push({ type: "text", text, bold });
}

export function serializeReportMarkdown(tokens: InlineToken[]): string {
  let out = "";
  let boldOpen = false;
  const flushBold = (want: boolean) => {
    if (want && !boldOpen) {
      out += "**";
      boldOpen = true;
    }
    if (!want && boldOpen) {
      out += "**";
      boldOpen = false;
    }
  };
  for (const token of tokens) {
    if (token.type === "citation") {
      flushBold(false);
      out += `[^${token.citationId}]`;
      continue;
    }
    flushBold(token.bold);
    out += token.text;
  }
  flushBold(false);
  return out;
}

export function goldNoteLinksToMarkers(markdown: string): string {
  return markdown.replace(
    /\[(\d+)\]\(#note-(citation-\d{3})\)/g,
    "[^$2]",
  );
}
