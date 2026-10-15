import { Accordion, Badge, Button } from "react-bootstrap";
import type { ResearchNote } from "../types";

export function ResearchAccordion({
  notes,
  onOpen,
}: {
  notes: ResearchNote[];
  onOpen: (note: ResearchNote) => void;
}) {
  if (!notes.length) return null;
  return (
    <Accordion className="mt-3">
      <Accordion.Item eventKey="research">
        <Accordion.Header>Saved web research ({notes.length})</Accordion.Header>
        <Accordion.Body>
          {notes.map((note) => (
            <div key={note.id} className="mb-3 pb-3 border-bottom">
              <div className="d-flex flex-wrap gap-2 align-items-center mb-2">
                {note.used_in_paragraph ? (
                  <Badge bg="success">Added to paragraph</Badge>
                ) : (
                  <Badge bg="secondary">Not in paragraph</Badge>
                )}
                <span className="small text-muted">{note.created_at}</span>
              </div>
              <div className="ai-proposal mb-2">{note.finding}</div>
              {note.notes ? (
                <p className="small mb-2">
                  <strong>Notes:</strong> {note.notes}
                </p>
              ) : null}
              {note.sources.map((source) => (
                <div key={source.url} className="small mb-1">
                  <a href={source.url} target="_blank" rel="noreferrer">
                    {source.title || source.url}
                  </a>
                </div>
              ))}
              <Button
                className="mt-2"
                size="sm"
                variant="outline-primary"
                onClick={() => onOpen(note)}
              >
                Open in assistant
              </Button>
            </div>
          ))}
        </Accordion.Body>
      </Accordion.Item>
    </Accordion>
  );
}
