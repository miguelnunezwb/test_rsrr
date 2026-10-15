import { useState } from "react";
import { Button, Card } from "react-bootstrap";
import { deleteResearchNotes } from "../api";
import { ParagraphEditor } from "../lexical/ParagraphEditor";
import { useEditorRegistry } from "../state/EditorRegistry";
import type { ChatTarget, ParagraphPayload, TablePayload } from "../types";
import { ConfirmDialog } from "./ConfirmDialog";
import { CoverageAccordion } from "./CoverageAccordion";
import { ResearchAccordion } from "./ResearchAccordion";
import { TableBlock } from "./TableBlock";

export function ParagraphCard({
  paragraph,
  tables,
  aiConfigured,
  webSearchConfigured,
  onChat,
  onResearchCleared,
}: {
  paragraph: ParagraphPayload;
  tables: TablePayload[];
  aiConfigured: boolean;
  webSearchConfigured: boolean;
  onChat: (target: ChatTarget) => void;
  onResearchCleared?: () => void;
}) {
  const registry = useEditorRegistry();
  const [current, setCurrent] = useState(paragraph.original_markdown);
  const [confirmRevert, setConfirmRevert] = useState(false);
  const [deleteResearch, setDeleteResearch] = useState(false);
  const notes = paragraph.research_notes || [];
  const edited = current.trim() !== paragraph.original_markdown.trim();
  return (
    <div className="mb-4">
      <Card>
        <Card.Body>
          <ParagraphEditor
            paragraphId={paragraph.paragraph_id}
            originalMarkdown={paragraph.original_markdown}
            onMarkdown={setCurrent}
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
          <div className="mt-3 d-flex gap-2 flex-wrap">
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
              disabled={!webSearchConfigured}
              onClick={() =>
                onChat({
                  type: "paragraph",
                  kind: "web_research",
                  paragraph,
                })
              }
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
              AI is not configured. Set OPENAI_API_KEY in the repo .env.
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
          />
        </div>
      ))}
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
    </div>
  );
}
