import {
  $createParagraphNode,
  $createTextNode,
  $getRoot,
  type LexicalEditor,
} from "lexical";
import { $isMarkNode } from "@lexical/mark";
import {
  parseReportMarkdown,
  serializeReportMarkdown,
  type InlineToken,
} from "@shared/markdownCitations";
import { $createCitationNode, $isCitationNode, CitationNode } from "./CitationNode";

export function $setMarkdown(markdown: string): void {
  const root = $getRoot();
  root.clear();
  const paragraph = $createParagraphNode();
  for (const token of parseReportMarkdown(markdown || "")) {
    if (token.type === "citation") {
      paragraph.append($createCitationNode(token.citationId));
      continue;
    }
    const text = $createTextNode(token.text);
    if (token.bold) text.toggleFormat("bold");
    paragraph.append(text);
  }
  root.append(paragraph);
}

function collectTokens(node: { getChildren?: () => Array<unknown> }, tokens: InlineToken[]): void {
  const children = node.getChildren?.() || [];
  for (const child of children) {
    if ($isCitationNode(child as never)) {
      const cite = child as ReturnType<typeof Object> & { getCitationId: () => string };
      tokens.push({
        type: "citation",
        citationId: cite.getCitationId(),
        kind: cite.getCitationId().startsWith("web-") ? "web" : "citation",
      });
      continue;
    }
    if ($isMarkNode(child as never)) {
      collectTokens(child as { getChildren?: () => Array<unknown> }, tokens);
      continue;
    }
    const textNode = child as {
      getTextContent: () => string;
      hasFormat?: (name: string) => boolean;
    };
    const text = textNode.getTextContent?.() || "";
    const bold = Boolean(textNode.hasFormat?.("bold"));
    if (text) tokens.push({ type: "text", text, bold });
  }
}

export function $getMarkdown(): string {
  const tokens: InlineToken[] = [];
  const root = $getRoot();
  for (const block of root.getChildren()) {
    collectTokens(block as { getChildren?: () => Array<unknown> }, tokens);
  }
  return serializeReportMarkdown(tokens);
}

export function setEditorMarkdown(editor: LexicalEditor, markdown: string): void {
  editor.update(() => {
    $setMarkdown(markdown);
  });
}

export function getEditorMarkdown(editor: LexicalEditor): string {
  return editor.getEditorState().read(() => $getMarkdown());
}

export function registerCitationNode() {
  return CitationNode;
}
