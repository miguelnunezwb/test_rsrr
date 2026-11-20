import { useState } from "react";
import { Button, Form } from "react-bootstrap";
import { addComment } from "../api";
import type { CommentItem, SourcesPayload } from "../types";
import { CommentCards } from "./CommentCards";

function sourceParagraphId(stepNumber: number): string {
  return `sources:${stepNumber}`;
}

export function SourcesPage({
  sources,
  country,
  versionId,
  comments,
  showResolved,
  onComments,
  onActiveThread,
  activeThreadId,
}: {
  sources: SourcesPayload;
  country: string;
  versionId: string;
  comments: CommentItem[];
  showResolved: boolean;
  onComments: (comments: CommentItem[]) => void;
  onActiveThread: (id: string | null) => void;
  activeThreadId: string | null;
}) {
  const steps = sources.steps || [];
  const [openSteps, setOpenSteps] = useState<Record<number, boolean>>({});
  const [drafts, setDrafts] = useState<Record<number, string>>({});
  if (!steps.length) {
    return <p className="text-muted">No source documents are in this run yet.</p>;
  }

  async function submit(stepNumber: number) {
    const body = (drafts[stepNumber] || "").trim();
    if (!body || !versionId) return;
    const created = await addComment({
      country,
      versionId,
      paragraphId: sourceParagraphId(stepNumber),
      body,
      quote: "",
    });
    onComments([...comments, created]);
    onActiveThread(created.thread_id);
    setDrafts((cur) => ({ ...cur, [stepNumber]: "" }));
  }

  return (
    <div>
      <p>
        This page shows the sources used to generate the sections of the report.
        The "Matched sections" column reports which sections of the report used
        that document.
      </p>
      {steps.map((step) => {
        const paragraphId = sourceParagraphId(step.step_number);
        const open = Boolean(openSteps[step.step_number]);
        return (
          <section key={step.step_number} className="mb-4">
            <h4>{step.step_name || `Step ${step.step_number}`}</h4>
            <table className="table table-sm sources-table">
              <colgroup>
                <col className="sources-col-document" />
                <col className="sources-col-matched" />
              </colgroup>
              <thead>
                <tr>
                  <th>Document</th>
                  <th>Matched sections</th>
                </tr>
              </thead>
              <tbody>
                {(step.documents || []).map((doc) => (
                  <tr key={doc.document_id}>
                    <td>{doc.document_title || doc.document_id}</td>
                    <td>
                      {(doc.matched_sections || []).length
                        ? doc.matched_sections.join(", ")
                        : "Not used in retrieval"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Button
              size="sm"
              variant="outline-primary"
              onClick={() =>
                setOpenSteps((cur) => ({ ...cur, [step.step_number]: true }))
              }
            >
              Add Comment
            </Button>
            {open ? (
              <div className="sources-comment-box">
                <button
                  type="button"
                  className="comment-composer-close"
                  onClick={() =>
                    setOpenSteps((cur) => ({ ...cur, [step.step_number]: false }))
                  }
                  aria-label="Hide comment box"
                >
                  ×
                </button>
                <CommentCards
                  comments={comments}
                  paragraphId={paragraphId}
                  activeThreadId={activeThreadId}
                  showResolved={showResolved}
                  onChange={onComments}
                  onActiveThread={onActiveThread}
                />
                {versionId ? (
                  <>
                    <Form.Control
                      as="textarea"
                      rows={2}
                      className="mt-2"
                      value={drafts[step.step_number] || ""}
                      onChange={(event) =>
                        setDrafts((cur) => ({
                          ...cur,
                          [step.step_number]: event.target.value,
                        }))
                      }
                      placeholder="Add a comment"
                    />
                    <Button
                      size="sm"
                      className="mt-2"
                      onClick={() => void submit(step.step_number)}
                    >
                      Comment
                    </Button>
                  </>
                ) : (
                  <p className="text-muted small mt-2 mb-0">
                    Save a version to add comments.
                  </p>
                )}
              </div>
            ) : null}
          </section>
        );
      })}
    </div>
  );
}
