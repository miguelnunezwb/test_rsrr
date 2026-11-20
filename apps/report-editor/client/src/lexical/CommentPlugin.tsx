import { useLexicalComposerContext } from "@lexical/react/LexicalComposerContext";
import {
  $createMarkNode,
  $isMarkNode,
  $unwrapMarkNode,
  $wrapSelectionInMarkNode,
  MarkNode,
} from "@lexical/mark";
import {
  $getRoot,
  $getSelection,
  $isElementNode,
  $isRangeSelection,
  $isTextNode,
  COMMAND_PRIORITY_LOW,
  SELECTION_CHANGE_COMMAND,
} from "lexical";
import { useEffect, useState } from "react";
import { addComment } from "../api";
import type { CommentItem } from "../types";

function $unwrapThread(threadId: string): void {
  const marks: MarkNode[] = [];
  const root = $getRoot();
  const visit = (node: { getChildren?: () => Array<unknown> }) => {
    const children = node.getChildren?.() || [];
    for (const child of children) {
      if ($isMarkNode(child as never) && (child as MarkNode).hasID(threadId)) {
        marks.push(child as MarkNode);
      } else {
        visit(child as { getChildren?: () => Array<unknown> });
      }
    }
  };
  visit(root);
  for (const mark of marks) $unwrapMarkNode(mark);
}

function $wrapQuote(quote: string, threadId: string): boolean {
  if (!quote) return false;
  const root = $getRoot();
  const block = root.getFirstChild();
  if (!block || !$isElementNode(block)) return false;
  const full = block.getTextContent();
  const first = full.indexOf(quote);
  if (first < 0) return false;
  if (full.indexOf(quote, first + 1) >= 0) return false;
  let offset = 0;
  for (const child of block.getChildren()) {
    if (!$isTextNode(child) && !$isMarkNode(child)) {
      offset += child.getTextContentSize();
      continue;
    }
    const text = child.getTextContent();
    const start = offset;
    const end = offset + text.length;
    offset = end;
    if (first >= start && first + quote.length <= end && $isTextNode(child)) {
      const local = first - start;
      const target = child.splitText(local, local + quote.length)[1] || child;
      const mark = $createMarkNode([threadId]);
      target.replace(mark);
      mark.append(target);
      return true;
    }
  }
  return false;
}

function selectionAnchor(editorRoot: HTMLElement | null): { top: number; left: number } | null {
  const wrap = editorRoot?.closest(".paragraph-editor-wrap") as HTMLElement | null;
  const native = window.getSelection();
  if (!wrap || !native || native.isCollapsed || native.rangeCount === 0) return null;
  const rect = native.getRangeAt(0).getBoundingClientRect();
  const wrapRect = wrap.getBoundingClientRect();
  return {
    top: rect.bottom - wrapRect.top + wrap.scrollTop + 6,
    left: Math.max(0, rect.left - wrapRect.left),
  };
}

export function CommentPlugin({
  country,
  versionId,
  paragraphId,
  comments,
  activeThreadId,
  onComments,
  onActiveThread,
}: {
  country: string;
  versionId: string;
  paragraphId: string;
  comments: CommentItem[];
  activeThreadId: string | null;
  onComments: (comments: CommentItem[]) => void;
  onActiveThread: (id: string | null) => void;
}) {
  const [editor] = useLexicalComposerContext();
  const [draft, setDraft] = useState("");
  const [open, setOpen] = useState(false);
  const [quote, setQuote] = useState("");
  const [anchor, setAnchor] = useState<{ top: number; left: number } | null>(null);

  useEffect(() => {
    return editor.registerCommand(
      SELECTION_CHANGE_COMMAND,
      () => {
        editor.getEditorState().read(() => {
          const selection = $getSelection();
          if (!$isRangeSelection(selection) || selection.isCollapsed()) {
            return;
          }
          const text = selection.getTextContent().trim();
          if (!text) return;
          setQuote(text);
          setOpen(true);
          setAnchor(selectionAnchor(editor.getRootElement()));
        });
        return false;
      },
      COMMAND_PRIORITY_LOW,
    );
  }, [editor]);

  useEffect(() => {
    editor.update(() => {
      const openThreads = comments.filter(
        (c) => !c.parent_id && c.status === "open" && c.paragraph_id === paragraphId,
      );
      for (const thread of openThreads) {
        let found = false;
        const visit = (node: { getChildren?: () => Array<unknown> }) => {
          for (const child of node.getChildren?.() || []) {
            if ($isMarkNode(child as never) && (child as MarkNode).hasID(thread.thread_id)) {
              found = true;
            } else {
              visit(child as { getChildren?: () => Array<unknown> });
            }
          }
        };
        visit($getRoot());
        if (!found) $wrapQuote(thread.quote, thread.thread_id);
      }
    });
  }, [comments, editor, paragraphId]);

  useEffect(() => {
    const root = editor.getRootElement();
    if (!root) return;
    const onClick = (event: MouseEvent) => {
      const mark = (event.target as HTMLElement).closest("mark");
      const ids = mark?.getAttribute("data-ids") || mark?.getAttribute("data-mark-id");
      if (!ids) return;
      onActiveThread(ids.split(",")[0] || null);
    };
    root.addEventListener("click", onClick);
    return () => root.removeEventListener("click", onClick);
  }, [editor, onActiveThread]);

  useEffect(() => {
    return editor.registerUpdateListener(() => {
      const root = editor.getRootElement();
      if (!root) return;
      root.querySelectorAll("mark").forEach((el) => {
        const ids = `${el.getAttribute("data-ids") || ""} ${el.getAttribute("data-mark-id") || ""}`;
        el.classList.toggle(
          "comment-mark-active",
          Boolean(activeThreadId) && ids.includes(activeThreadId || ""),
        );
      });
    });
  }, [activeThreadId, editor]);

  async function submit() {
    const body = draft.trim();
    if (!body || !quote) return;
    const created = await addComment({
      country,
      versionId,
      paragraphId,
      body,
      quote,
    });
    editor.update(() => {
      const selection = $getSelection();
      if ($isRangeSelection(selection) && !selection.isCollapsed()) {
        $wrapSelectionInMarkNode(selection, selection.isBackward(), created.thread_id);
      }
    });
    onComments([...comments, created]);
    onActiveThread(created.thread_id);
    setDraft("");
    setOpen(false);
  }

  function hide() {
    setOpen(false);
    setDraft("");
  }

  useEffect(() => {
    editor.update(() => {
      const resolved = comments.filter(
        (c) => !c.parent_id && c.status === "resolved" && c.paragraph_id === paragraphId,
      );
      for (const thread of resolved) $unwrapThread(thread.thread_id);
    });
  }, [comments, editor, paragraphId]);

  if (!open) return null;
  return (
    <div
      className="comment-composer"
      style={
        anchor
          ? { top: anchor.top, left: anchor.left }
          : undefined
      }
    >
      <button type="button" className="comment-composer-close" onClick={hide} aria-label="Hide comment box">
        ×
      </button>
      <textarea
        className="form-control form-control-sm"
        rows={2}
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        placeholder="Add a comment"
      />
      <button type="button" className="btn btn-sm btn-primary mt-1" onClick={() => void submit()}>
        Comment
      </button>
    </div>
  );
}

export { MarkNode };
