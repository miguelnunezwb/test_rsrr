import { LexicalComposer } from "@lexical/react/LexicalComposer";
import { ContentEditable } from "@lexical/react/LexicalContentEditable";
import { LexicalErrorBoundary } from "@lexical/react/LexicalErrorBoundary";
import { HistoryPlugin } from "@lexical/react/LexicalHistoryPlugin";
import { OnChangePlugin } from "@lexical/react/LexicalOnChangePlugin";
import { RichTextPlugin } from "@lexical/react/LexicalRichTextPlugin";
import { useLexicalComposerContext } from "@lexical/react/LexicalComposerContext";
import {
  $getNearestNodeFromDOMNode,
  $getRoot,
  $isElementNode,
  CLICK_COMMAND,
  COMMAND_PRIORITY_LOW,
  type LexicalNode,
} from "lexical";
import { useEffect, useState } from "react";
import {
  citationsForClick,
  type SentenceToken,
} from "@shared/sentenceCitations";
import { $isCitationNode, CitationNode } from "./CitationNode";
import { $getMarkdown, $setMarkdown } from "./markdown";
import { CommentPlugin, MarkNode } from "./CommentPlugin";
import { useCitationUi } from "../state/CitationUi";
import { useEditorRegistry } from "../state/EditorRegistry";
import type { CommentItem } from "../types";

function $flattenSentenceTokens(node: LexicalNode, tokens: SentenceToken[]): void {
  if ($isCitationNode(node)) {
    tokens.push({
      type: "citation",
      id: node.getKey(),
      citationId: node.getCitationId(),
    });
    return;
  }
  if ($isElementNode(node)) {
    for (const child of node.getChildren()) {
      $flattenSentenceTokens(child, tokens);
    }
    return;
  }
  const text = node.getTextContent();
  if (text) tokens.push({ type: "text", id: node.getKey(), text });
}

function caretOffset(event: MouseEvent): number {
  const doc = document as Document & {
    caretPositionFromPoint?: (
      x: number,
      y: number,
    ) => { offset: number } | null;
  };
  if (typeof document.caretRangeFromPoint === "function") {
    return document.caretRangeFromPoint(event.clientX, event.clientY)?.startOffset ?? 0;
  }
  return doc.caretPositionFromPoint?.(event.clientX, event.clientY)?.offset ?? 0;
}

function BootstrapPlugin({
  paragraphId,
  originalMarkdown,
  onSaveState,
  onMarkdown,
}: {
  paragraphId: string;
  originalMarkdown: string;
  onSaveState: (state: "saving" | "saved") => void;
  onMarkdown?: (markdown: string) => void;
}) {
  const [editor] = useLexicalComposerContext();
  const { show, hide } = useCitationUi();
  const registry = useEditorRegistry();

  useEffect(() => {
    editor.update(() => $setMarkdown(originalMarkdown));
    registry.setMarkdown(paragraphId, originalMarkdown);
  }, [editor, originalMarkdown, paragraphId, registry]);

  useEffect(() => {
    return registry.registerApplier(paragraphId, (markdown) => {
      editor.update(() => $setMarkdown(markdown));
    });
  }, [editor, paragraphId, registry]);

  useEffect(() => {
    return editor.registerCommand(
      CLICK_COMMAND,
      (event) => {
        const mouse = event as MouseEvent;
        const target = mouse.target as HTMLElement | null;
        const chip = target?.closest("[data-citation-id]") as HTMLElement | null;
        if (chip?.dataset.citationId) {
          show(chip.dataset.citationId, mouse.clientX, mouse.clientY, true);
          return true;
        }
        editor.getEditorState().read(() => {
          if (!target) return;
          const node: LexicalNode | null = $getNearestNodeFromDOMNode(target);
          if (!node || $isElementNode(node)) return;
          const para = node.getTopLevelElement() || $getRoot().getFirstChild();
          if (!para || !$isElementNode(para)) return;
          const tokens: SentenceToken[] = [];
          $flattenSentenceTokens(para, tokens);
          const ids = citationsForClick(tokens, node.getKey(), caretOffset(mouse));
          if (ids.length >= 1) {
            show(ids[ids.length - 1], mouse.clientX, mouse.clientY, true);
          }
        });
        return false;
      },
      COMMAND_PRIORITY_LOW,
    );
  }, [editor, show]);

  useEffect(() => {
    const root = editor.getRootElement();
    if (!root) return;
    const onMouseOver = (event: MouseEvent) => {
      const chip = (event.target as HTMLElement).closest(
        "[data-citation-id]",
      ) as HTMLElement | null;
      if (!chip?.dataset.citationId) return;
      show(chip.dataset.citationId, event.clientX, event.clientY, false);
    };
    const onMouseOut = (event: MouseEvent) => {
      if ((event.target as HTMLElement).closest("[data-citation-id]")) hide(true);
    };
    root.addEventListener("mouseover", onMouseOver);
    root.addEventListener("mouseout", onMouseOut);
    return () => {
      root.removeEventListener("mouseover", onMouseOver);
      root.removeEventListener("mouseout", onMouseOut);
    };
  }, [editor, hide, show]);

  return (
    <OnChangePlugin
      onChange={(state) => {
        onSaveState("saving");
        const markdown = state.read(() => $getMarkdown());
        registry.setMarkdown(paragraphId, markdown);
        onMarkdown?.(markdown);
      }}
    />
  );
}

export function ParagraphEditor({
  paragraphId,
  originalMarkdown,
  onMarkdown,
  country,
  versionId,
  comments,
  activeThreadId,
  onComments,
  onActiveThread,
}: {
  paragraphId: string;
  originalMarkdown: string;
  onMarkdown?: (markdown: string) => void;
  country: string;
  versionId: string;
  comments: CommentItem[];
  activeThreadId: string | null;
  onComments: (comments: CommentItem[]) => void;
  onActiveThread: (id: string | null) => void;
}) {
  const [saveState, setSaveState] = useState<"saving" | "saved">("saved");

  useEffect(() => {
    if (saveState !== "saving") return;
    const t = window.setTimeout(() => setSaveState("saved"), 400);
    return () => window.clearTimeout(t);
  }, [saveState]);

  return (
    <>
      <div className="paragraph-editor-wrap">
        <LexicalComposer
          initialConfig={{
            namespace: `para-${paragraphId}`,
            onError: (err) => console.error(err),
            theme: {
              paragraph: "mb-0",
              text: { bold: "fw-bold" },
              mark: "comment-mark",
            },
            nodes: [CitationNode, MarkNode],
          }}
        >
          <RichTextPlugin
            contentEditable={
              <ContentEditable className="paragraph-editor" spellCheck={false} />
            }
            placeholder={null}
            ErrorBoundary={LexicalErrorBoundary}
          />
          <HistoryPlugin />
          <BootstrapPlugin
            paragraphId={paragraphId}
            originalMarkdown={originalMarkdown}
            onSaveState={setSaveState}
            onMarkdown={onMarkdown}
          />
          {versionId ? (
            <CommentPlugin
              country={country}
              versionId={versionId}
              paragraphId={paragraphId}
              comments={comments}
              activeThreadId={activeThreadId}
              onComments={onComments}
              onActiveThread={onActiveThread}
            />
          ) : null}
        </LexicalComposer>
      </div>
      <div className="save-indicator text-muted">
        {saveState === "saved" ? "Saved" : "Saving..."}
      </div>
    </>
  );
}
