import {
  $createParagraphNode,
  $createTextNode,
  $getRoot,
  type LexicalEditor,
} from "lexical";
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

export function $getMarkdown(): string {
  const tokens: InlineToken[] = [];
  const root = $getRoot();
  for (const block of root.getChildren()) {
    for (const child of block.getChildren()) {
      if ($isCitationNode(child)) {
        tokens.push({
          type: "citation",
          citationId: child.getCitationId(),
          kind: child.getCitationId().startsWith("web-") ? "web" : "citation",
        });
        continue;
      }
      const text = child.getTextContent();
      const bold =
        "hasFormat" in child && typeof child.hasFormat === "function"
          ? Boolean(child.hasFormat("bold"))
          : false;
      if (text) tokens.push({ type: "text", text, bold });
    }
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
