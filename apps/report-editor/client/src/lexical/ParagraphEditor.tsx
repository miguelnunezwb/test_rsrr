import { CollaborationPlugin } from "@lexical/react/LexicalCollaborationPlugin";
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
  CLICK_COMMAND,
  COMMAND_PRIORITY_LOW,
  type LexicalNode,
} from "lexical";
import { useEffect, useRef, useState } from "react";
import { $isCitationNode, CitationNode } from "./CitationNode";
import { $getMarkdown, $setMarkdown } from "./markdown";
import { bindProviderFactory, useYjsRoom } from "../yjs/YjsContext";
import { useCitationUi } from "../state/CitationUi";
import { useEditorRegistry } from "../state/EditorRegistry";

function BootstrapPlugin({
  paragraphId,
  onSaveState,
  onMarkdown,
}: {
  paragraphId: string;
  onSaveState: (state: "saving" | "saved") => void;
  onMarkdown?: (markdown: string) => void;
}) {
  const [editor] = useLexicalComposerContext();
  const { show, hide } = useCitationUi();
  const registry = useEditorRegistry();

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
          if (!node) return;
          const para = node.getTopLevelElement() || $getRoot().getFirstChild();
          if (!para) return;
          let collecting = false;
          let current: string[] = [];
          const ids: string[] = [];
          for (const child of para.getChildren()) {
            if (child.getKey() === node.getKey()) collecting = true;
            if ($isCitationNode(child)) {
              current.push(child.getCitationId());
              continue;
            }
            if (/[.?!]/.test(child.getTextContent())) {
              if (collecting) ids.push(...current);
              current = [];
              collecting = false;
            }
          }
          if (collecting) ids.push(...current);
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

function SeedPlugin({ markdown }: { markdown: string }) {
  const [editor] = useLexicalComposerContext();
  const { synced } = useYjsRoom();
  const seeded = useRef(false);
  useEffect(() => {
    if (!synced || seeded.current) return;
    editor.update(() => {
      const root = $getRoot();
      const hasText = root.getTextContent().trim().length > 0;
      const hasCite = root.getChildren().some((block) =>
        block.getChildren().some((child) => $isCitationNode(child)),
      );
      if (hasText || hasCite) {
        seeded.current = true;
        return;
      }
      $setMarkdown(markdown);
      seeded.current = true;
    });
  }, [editor, markdown, synced]);
  return null;
}

export function ParagraphEditor({
  paragraphId,
  originalMarkdown,
  onMarkdown,
}: {
  paragraphId: string;
  originalMarkdown: string;
  onMarkdown?: (markdown: string) => void;
}) {
  const { provider, synced } = useYjsRoom();
  const [saveState, setSaveState] = useState<"saving" | "saved">("saved");
  const registry = useEditorRegistry();

  useEffect(() => {
    registry.setMarkdown(paragraphId, originalMarkdown);
  }, [originalMarkdown, paragraphId, registry]);

  useEffect(() => {
    if (saveState !== "saving") return;
    if (!synced) return;
    const t = window.setTimeout(() => setSaveState("saved"), 400);
    return () => window.clearTimeout(t);
  }, [synced, saveState]);

  return (
    <>
      <LexicalComposer
        initialConfig={{
          namespace: `para-${paragraphId}`,
          onError: (err) => console.error(err),
          theme: { paragraph: "mb-0", text: { bold: "fw-bold" } },
          nodes: [CitationNode],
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
        <CollaborationPlugin
          id={paragraphId}
          providerFactory={bindProviderFactory(provider) as never}
          shouldBootstrap={false}
        />
        <SeedPlugin markdown={originalMarkdown} />
        <BootstrapPlugin
          paragraphId={paragraphId}
          onSaveState={setSaveState}
          onMarkdown={onMarkdown}
        />
      </LexicalComposer>
      <div className="save-indicator text-muted">
        {saveState === "saved" ? "Saved" : "Saving..."}
      </div>
    </>
  );
}
