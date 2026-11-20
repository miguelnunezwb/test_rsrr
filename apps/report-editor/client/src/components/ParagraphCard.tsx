import { useState } from "react";
import { Button, Card } from "react-bootstrap";
import { deleteResearchNotes } from "../api";
import { ParagraphEditor } from "../lexical/ParagraphEditor";
import { useEditorRegistry } from "../state/EditorRegistry";
import type {
  ChatTarget,
  CommentItem,
  ParagraphPayload,
  SpecTarget,
  TablePayload,
} from "../types";
import { CommentCards } from "./CommentCards";
import { ConfirmDialog } from "./ConfirmDialog";
import { CoverageAccordion } from "./CoverageAccordion";
import { ResearchAccordion } from "./ResearchAccordion";
import { TableBlock } from "./TableBlock";

export function ParagraphCard({
  paragraph,
  tables,
  aiConfigured,
  onChat,
  onSpec,
  onResearchCleared,
  country,
  versionId,
  comments,
  activeThreadId,
  showResolved,
  onComments,
  onActiveThread,
}: {
  paragraph: ParagraphPayload;
  tables: TablePayload[];
  aiConfigured: boolean;
  onChat: (target: ChatTarget) => void;
  onSpec: (target: SpecTarget) => void;
  onResearchCleared?: () => void;
  country: string;
  versionId: string;
  comments: CommentItem[];
  activeThreadId: string | null;
  showResolved: boolean;
  onComments: (comments: CommentItem[]) => void;
  onActiveThread: (id: string | null) => void;
}) {
  const registry = useEditorRegistry();
  const [current, setCurrent] = useState(paragraph.original_markdown);
  const [confirmRevert, setConfirmRevert] = useState(false);
  const [deleteResearch, setDeleteResearch] = useState(false);
  const [webUnavailable, setWebUnavailable] = useState(false);
  const notes = paragraph.research_notes || [];
  const edited = current.trim() !== paragraph.original_markdown.trim();
  const roots = comments.filter(
    (item) =>
      item.paragraph_id === paragraph.paragraph_id &&
      !item.parent_id &&
      (showResolved || item.status === "open"),
  );
  return (
    <div
      className={`mb-4 paragraph-with-comments${roots.length ? " has-comment-cards" : ""}`}
    >
      <div>
        <Card>
          <Card.Body>
            <ParagraphEditor
              paragraphId={paragraph.paragraph_id}
              originalMarkdown={paragraph.original_markdown}
              onMarkdown={setCurrent}
              country={country}
              versionId={versionId}
              comments={comments}
              activeThreadId={activeThreadId}
              onComments={onComments}
              onActiveThread={onActiveThread}
            />
            <CoverageAccordion paragraph={paragraph} edited={edited} />
            <ResearchAccordion
              notes={notes}
              onOpen={(note) =>
                onChat({
                  type: "paragraph",
                  kind: "web_research",
                  paragraph,
                  researchNote: note,
                })
              }
            />
            <div className="mt-3">
              <button
                type="button"
                className="btn btn-link p-0 spec-link"
                onClick={() =>
                  onSpec({
                    type: "paragraph",
                    id: paragraph.paragraph_id,
                    specYaml: paragraph.spec_yaml || "",
                  })
                }
              >
                Go to prompt template
              </button>
            </div>
            <div className="mt-2 d-flex gap-2 flex-wrap">
              <Button
                variant="primary"
                disabled={!aiConfigured}
                onClick={() =>
                  onChat({
                    type: "paragraph",
                    kind: "ai_edit",
                    paragraph,
                  })
                }
              >
                Add AI edits
              </Button>
              <Button
                variant="outline-primary"
                onClick={() => setWebUnavailable(true)}
              >
                Add Web Research
              </Button>
              <Button
                variant="outline-secondary"
                onClick={() => setConfirmRevert(true)}
              >
                Revert
              </Button>
            </div>
            {!aiConfigured ? (
              <div className="small text-muted mt-2">
                AI is not configured. The app service principal needs Can query
                on databricks-claude-sonnet-5-5.
              </div>
            ) : null}
          </Card.Body>
        </Card>
        {tables.map((table) => (
          <div className="mt-3" key={table.table_id}>
            <TableBlock
              table={table}
              aiConfigured={aiConfigured}
              onAiEdit={() =>
                onChat({
                  type: "table",
                  kind: "ai_edit",
                  table,
                })
              }
              onSpec={() =>
                onSpec({
                  type: "table",
                  id: table.table_id,
                  specYaml: table.spec_yaml || "",
                })
              }
            />
          </div>
        ))}
      </div>
      <CommentCards
        comments={comments}
        paragraphId={paragraph.paragraph_id}
        activeThreadId={activeThreadId}
        showResolved={showResolved}
        onChange={onComments}
        onActiveThread={onActiveThread}
      />
      <ConfirmDialog
        show={confirmRevert}
        message="Are you sure you want to revert changes for this paragraph?"
        onYes={async () => {
          registry.applyMarkdown(
            paragraph.paragraph_id,
            paragraph.original_markdown,
          );
          setCurrent(paragraph.original_markdown);
          if (deleteResearch) {
            await deleteResearchNotes(paragraph.paragraph_id);
            onResearchCleared?.();
          }
          setConfirmRevert(false);
          setDeleteResearch(false);
        }}
        onNo={() => {
          setConfirmRevert(false);
          setDeleteResearch(false);
        }}
        optionLabel={
          notes.length ? "Also delete saved web research" : undefined
        }
        optionChecked={deleteResearch}
        onOptionChange={setDeleteResearch}
      />
      <ConfirmDialog
        show={webUnavailable}
        message="Web research is not available until MAI models are added."
        okay
        onYes={() => setWebUnavailable(false)}
        onNo={() => setWebUnavailable(false)}
      />
    </div>
  );
}
