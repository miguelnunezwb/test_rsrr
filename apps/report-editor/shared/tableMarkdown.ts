import {
  citationKind,
  citationNumber,
  parseReportMarkdown,
  type InlineToken,
} from "./markdownCitations.ts";

export type TableGrid = {
  headers: string[];
  rows: string[][];
};

function splitRow(line: string): string[] {
  const parts: string[] = [];
  let cur = "";
  for (let i = 0; i < line.length; i += 1) {
    if (line[i] === "\\" && line[i + 1] === "|") {
      cur += "|";
      i += 1;
      continue;
    }
    if (line[i] === "|") {
      parts.push(cur.trim());
      cur = "";
      continue;
    }
    cur += line[i];
  }
  parts.push(cur.trim());
  if (parts[0] === "") parts.shift();
  if (parts.length && parts[parts.length - 1] === "") parts.pop();
  return parts;
}

function isSeparator(line: string): boolean {
  const trimmed = line.trim();
  return trimmed.includes("-") && /^[\s|:.-]+$/.test(trimmed.replace(/\\/g, ""));
}

export function parseTableMarkdown(markdown: string): TableGrid {
  const lines = markdown
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line.length > 0);
  if (!lines.length) return { headers: [], rows: [] };
  const headers = splitRow(lines[0]);
  let start = 1;
  if (lines[1] && isSeparator(lines[1])) start = 2;
  const rows = lines.slice(start).map((line) => {
    const cells = splitRow(line);
    while (cells.length < headers.length) cells.push("");
    return cells.slice(0, headers.length);
  });
  return { headers, rows };
}

function escapeCell(text: string): string {
  return text.replace(/\|/g, "\\|");
}

export function serializeTableMarkdown(grid: TableGrid): string {
  if (!grid.headers.length) return "";
  const rowLine = (cells: string[]) =>
    `| ${cells.map((cell) => escapeCell(cell)).join(" | ")} |`;
  const sep = `| ${grid.headers.map(() => "---").join(" | ")} |`;
  return [rowLine(grid.headers), sep, ...grid.rows.map(rowLine)].join("\n");
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function tokensToHtml(tokens: InlineToken[]): string {
  return tokens
    .map((token) => {
      if (token.type === "citation") {
        const kind = citationKind(token.citationId);
        const num = citationNumber(token.citationId);
        const label = kind === "web" ? `W${num}` : String(num);
        const cls =
          kind === "web" ? "citation-chip citation-chip-web" : "citation-chip";
        return `<button type="button" class="${cls}" data-citation-id="${token.citationId}" contenteditable="false">${label}</button>`;
      }
      const text = escapeHtml(token.text);
      return token.bold ? `<strong>${text}</strong>` : text;
    })
    .join("");
}

export function cellMarkdownToHtml(markdown: string): string {
  const lines = markdown.split(/<br\s*\/?>/i);
  return lines
    .map((line) => {
      const bullet = /^\s*•\s*/.test(line);
      const body = bullet ? line.replace(/^\s*•\s*/, "") : line;
      const inner = tokensToHtml(parseReportMarkdown(body));
      return `<div class="${bullet ? "cell-bullet" : "cell-line"}">${inner}</div>`;
    })
    .join("");
}

function serializeInline(node: Node): string {
  if (node.nodeType === Node.TEXT_NODE) return node.textContent || "";
  if (!(node instanceof HTMLElement)) return "";
  const citationId = node.dataset.citationId;
  if (citationId) return `[^${citationId}]`;
  if (node.tagName === "BR") return "";
  if (node.tagName === "STRONG" || node.tagName === "B") {
    return `**${[...node.childNodes].map(serializeInline).join("")}**`;
  }
  return [...node.childNodes].map(serializeInline).join("");
}

export function cellHtmlToMarkdown(root: HTMLElement): string {
  const blocks = [...root.children];
  const nodes = blocks.length ? blocks : [root];
  const lines = nodes.map((block) => {
    const el = block as HTMLElement;
    const bullet = el.classList?.contains("cell-bullet");
    let line = serializeInline(el).replace(/\s+/g, " ").trim();
    if (bullet && line && !line.startsWith("•")) line = `• ${line}`;
    return line;
  });
  return lines.join("<br>");
}

export function stripFence(markdown: string): string {
  return markdown
    .trim()
    .replace(/^```(?:markdown|md)?\s*/i, "")
    .replace(/\s*```$/, "")
    .trim();
}
