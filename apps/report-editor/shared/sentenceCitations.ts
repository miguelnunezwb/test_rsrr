import { ANY_CITE_RE } from "./markdownCitations.ts";

export type SentenceSpan = {
  start: number;
  end: number;
  text: string;
};

const BOUNDARY = /[.?!](?:\[\^(?:citation|web)-\d{3}\])*(?:\s+|$)/g;

export function sentences(text: string): SentenceSpan[] {
  const spans: SentenceSpan[] = [];
  let start = 0;
  const re = new RegExp(BOUNDARY.source, "g");
  let match: RegExpExecArray | null;
  while ((match = re.exec(text)) !== null) {
    const end = match.index + match[0].length;
    const slice = text.slice(start, end).trim();
    if (slice) spans.push({ start, end, text: slice });
    start = end;
  }
  if (start < text.length) {
    const slice = text.slice(start).trim();
    if (slice) spans.push({ start, end: text.length, text: slice });
  }
  return spans;
}

export function sentenceAt(text: string, offset: number): SentenceSpan | null {
  if (!text) return null;
  const clamped = Math.max(0, Math.min(offset, Math.max(text.length - 1, 0)));
  const all = sentences(text);
  for (const span of all) {
    if (clamped >= span.start && clamped < span.end) return span;
  }
  return all.at(-1) ?? null;
}

export function citationsInText(text: string): string[] {
  const ids: string[] = [];
  const re = new RegExp(ANY_CITE_RE.source, "g");
  for (const match of text.matchAll(re)) {
    ids.push(match[1]);
  }
  return ids;
}

export function citationsInSentenceAt(
  text: string,
  offset: number,
): string[] {
  const sentence = sentenceAt(text, offset);
  if (!sentence) return [];
  return citationsInText(sentence.text);
}

export type SentenceToken =
  | { type: "text"; id: string; text: string }
  | { type: "citation"; id: string; citationId: string };

export function plainMarkdownFromTokens(tokens: SentenceToken[]): string {
  let out = "";
  for (const token of tokens) {
    out += token.type === "citation" ? `[^${token.citationId}]` : token.text;
  }
  return out;
}

export function markdownOffsetForClick(
  tokens: SentenceToken[],
  tokenId: string,
  localOffset: number,
): number | null {
  let offset = 0;
  for (const token of tokens) {
    const length =
      token.type === "citation"
        ? `[^${token.citationId}]`.length
        : token.text.length;
    if (token.id === tokenId) {
      return offset + Math.max(0, Math.min(localOffset, length));
    }
    offset += length;
  }
  return null;
}

export function citationsForClick(
  tokens: SentenceToken[],
  tokenId: string,
  localOffset: number,
): string[] {
  const offset = markdownOffsetForClick(tokens, tokenId, localOffset);
  if (offset == null) return [];
  return citationsInSentenceAt(plainMarkdownFromTokens(tokens), offset);
}
