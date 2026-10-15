import { Badge, Card } from "react-bootstrap";
import { useCitationUi } from "../state/CitationUi";

export function CitationPopover() {
  const { open, hide, lookup } = useCitationUi();
  if (!open) return null;
  const citation = lookup(open.citationId);
  const isWeb = open.citationId.startsWith("web-");
  return (
    <div
      className="citation-popover position-fixed"
      style={{
        left: Math.min(open.x, window.innerWidth - 360),
        top: open.y + 12,
        zIndex: 1080,
      }}
    >
      <Card>
        <Card.Body>
          <div className="d-flex justify-content-between align-items-start mb-2">
            <Badge bg={isWeb ? "info" : "secondary"}>
              {isWeb ? "Web" : "Source document"}
            </Badge>
            <button
              type="button"
              className="citation-close"
              aria-label="Close"
              onClick={() => hide()}
            >
              ×
            </button>
          </div>
          {citation ? (
            <>
              <div className="fw-bold">{citation.document_title || open.citationId}</div>
              {citation.source_location ? (
                isWeb ? (
                  <div>
                    <a
                      href={citation.source_location}
                      target="_blank"
                      rel="noreferrer"
                    >
                      {citation.source_location}
                    </a>
                  </div>
                ) : (
                  <div className="text-muted">{citation.source_location}</div>
                )
              ) : null}
              {open.sticky && citation.original_excerpt ? (
                <p className="mt-2 mb-0">“{citation.original_excerpt}”</p>
              ) : null}
            </>
          ) : (
            <div>Unknown citation {open.citationId}</div>
          )}
        </Card.Body>
      </Card>
    </div>
  );
}
