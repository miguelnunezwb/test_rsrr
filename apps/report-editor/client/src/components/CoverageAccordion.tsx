import { Accordion, Badge, ListGroup } from "react-bootstrap";
import type { ParagraphPayload } from "../types";
import { useCitationUi } from "../state/CitationUi";

function BulletList({ items }: { items: string[] }) {
  if (!items.length) return <div className="text-muted">None</div>;
  return (
    <ul className="mb-2">
      {items.map((item) => (
        <li key={item}>{item}</li>
      ))}
    </ul>
  );
}

export function CoverageAccordion({
  paragraph,
  edited,
}: {
  paragraph: ParagraphPayload;
  edited: boolean;
}) {
  const { show } = useCitationUi();
  const summary = paragraph.coverage_summary;
  if (!summary && paragraph.coverage_questions.length === 0) {
    return (
      <Accordion className="mt-3">
        <Accordion.Item eventKey="0">
          <Accordion.Header>Show Coverage Report</Accordion.Header>
          <Accordion.Body>No coverage report for this paragraph.</Accordion.Body>
        </Accordion.Item>
      </Accordion>
    );
  }
  return (
    <Accordion className="mt-3">
      <Accordion.Item eventKey="0">
        <Accordion.Header>Show Coverage Report</Accordion.Header>
        <Accordion.Body>
          {edited ? (
            <p className="text-muted">
              Edited since this coverage report was generated.
            </p>
          ) : null}
          {summary ? (
            <p>
              <strong>{summary.paragraph_coverage_label}</strong>
              {summary.paragraph_coverage_score != null
                ? ` (score: ${summary.paragraph_coverage_score})`
                : ""}
              {summary.paragraph_coverage_explanation
                ? ` ${summary.paragraph_coverage_explanation}`
                : ""}
            </p>
          ) : null}
          {paragraph.coverage_questions.map((q) => (
            <div key={q.paragraph_question} className="mb-3">
              <div className="fw-bold">
                {q.coverage_label || "Unscored"}
                {q.coverage_score != null ? ` (score: ${q.coverage_score})` : ""}
              </div>
              <div className="mb-2">{q.paragraph_question}</div>
              <div className="small fw-bold">Supported information</div>
              <BulletList items={q.supported_information} />
              <div className="small fw-bold">Missing information</div>
              <BulletList items={q.missing_information} />
              <div className="small fw-bold">Suggested additional information</div>
              <BulletList items={q.suggested_additional_information} />
              {q.coverage_explanation ? (
                <p className="small text-muted">{q.coverage_explanation}</p>
              ) : null}
            </div>
          ))}
          {paragraph.coverage_sources.length ? (
            <>
              <div className="small fw-bold">Supporting sources</div>
              <ListGroup>
                {paragraph.coverage_sources.map((c) => (
                  <ListGroup.Item
                    action
                    key={c.citation_id}
                    onClick={(event) =>
                      show(c.citation_id, event.clientX, event.clientY, true)
                    }
                  >
                    <Badge bg="secondary" className="me-2">
                      Source document
                    </Badge>
                    {c.document_title} {c.source_location}
                  </ListGroup.Item>
                ))}
              </ListGroup>
            </>
          ) : null}
        </Accordion.Body>
      </Accordion.Item>
    </Accordion>
  );
}
