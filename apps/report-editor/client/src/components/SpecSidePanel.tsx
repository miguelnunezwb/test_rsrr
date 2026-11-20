import { useEffect, useState } from "react";
import { Button, Form, Offcanvas, Spinner } from "react-bootstrap";
import { fetchSpec, fetchSpecRequests, saveSpecRequest } from "../api";
import type { SpecEditRequest, SpecTarget } from "../types";

function requestLabel(item: SpecEditRequest): string {
  const time = new Date(item.created_at).toISOString().replace("T", " ").slice(0, 19);
  return `${item.username} · ${time}Z`;
}

export function SpecSidePanel({
  show,
  country,
  target,
  onHide,
}: {
  show: boolean;
  country: string;
  target: SpecTarget | null;
  onHide: () => void;
}) {
  const [requests, setRequests] = useState<SpecEditRequest[]>([]);
  const [selected, setSelected] = useState("original");
  const [originalYaml, setOriginalYaml] = useState("");
  const [draftYaml, setDraftYaml] = useState("");
  const [draftComment, setDraftComment] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [loadingSpec, setLoadingSpec] = useState(false);

  const targetId = target?.id || "";
  const targetType = target?.type;
  const viewing = requests.find((item) => item.id === selected);

  useEffect(() => {
    setSelected("original");
    setDraftComment("");
    setError(null);
    setOriginalYaml(target?.specYaml || "");
    setDraftYaml(target?.specYaml || "");
    if (!show || !targetType || !targetId) {
      setRequests([]);
      return;
    }
    let cancelled = false;
    setLoadingSpec(true);
    Promise.all([
      fetchSpec(country, targetType, targetId),
      fetchSpecRequests(country, targetType, targetId),
    ])
      .then(([yamlText, rows]) => {
        if (cancelled) return;
        setOriginalYaml(yamlText);
        setDraftYaml(yamlText);
        setRequests(rows);
      })
      .catch((err) => {
        if (cancelled) return;
        setRequests([]);
        setError(err instanceof Error ? err.message : String(err));
      })
      .finally(() => {
        if (!cancelled) setLoadingSpec(false);
      });
    return () => {
      cancelled = true;
    };
  }, [show, country, targetId, targetType, target?.specYaml]);

  async function onSave() {
    if (!targetType || !targetId) return;
    setBusy(true);
    setError(null);
    try {
      const created = await saveSpecRequest({
        country,
        targetType,
        targetId,
        yamlText: draftYaml,
        comment: draftComment,
      });
      setRequests((cur) => [created, ...cur]);
      setSelected(created.id);
      setDraftComment("");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Offcanvas show={show} onHide={onHide} placement="end" style={{ width: "28rem" }}>
      <Offcanvas.Header closeButton>
        <Offcanvas.Title>Prompt template</Offcanvas.Title>
      </Offcanvas.Header>
      <Offcanvas.Body>
        {target ? (
          <p className="small">
            {target.type === "paragraph" ? "Paragraph" : "Table"}:{" "}
            <code>{target.id}</code>
          </p>
        ) : null}
        <Form.Group className="mb-3" controlId="specRequestSelect">
          <Form.Label>View requested edits or comments</Form.Label>
          <Form.Select
            value={selected}
            onChange={(event) => setSelected(event.target.value)}
          >
            <option value="original">Original Prompt Spec</option>
            {requests.map((item) => (
              <option key={item.id} value={item.id}>
                {requestLabel(item)}
              </option>
            ))}
          </Form.Select>
        </Form.Group>
        {loadingSpec ? (
          <div className="d-flex align-items-center gap-2 text-muted">
            <Spinner animation="border" size="sm" />
            <span>Loading prompt spec</span>
          </div>
        ) : selected === "original" ? (
          <>
            <div className="fw-bold mb-2">Original Prompt Spec</div>
            <pre className="spec-yaml-view">
              {originalYaml || "No prompt spec is stored for this item."}
            </pre>
            <p className="fw-bold mt-3">Request edits to spec.</p>
            <Form.Control
              as="textarea"
              className="spec-yaml-edit"
              rows={14}
              value={draftYaml}
              onChange={(event) => setDraftYaml(event.target.value)}
            />
            <Form.Control
              as="textarea"
              className="mt-2"
              rows={3}
              value={draftComment}
              onChange={(event) => setDraftComment(event.target.value)}
              placeholder="Comment"
            />
            <Button className="mt-2" onClick={() => void onSave()} disabled={busy || !target}>
              {busy ? "Saving..." : "Save"}
            </Button>
          </>
        ) : viewing ? (
          <>
            <div className="fw-bold mb-2">{requestLabel(viewing)}</div>
            <pre className="spec-yaml-view">{viewing.yaml_text}</pre>
            {viewing.comment ? (
              <p className="mt-3 mb-0">{viewing.comment}</p>
            ) : (
              <p className="mt-3 mb-0 text-muted">No comment.</p>
            )}
          </>
        ) : null}
        {busy && selected === "original" ? (
          <div className="mt-2 text-muted">
            <Spinner animation="border" size="sm" />
          </div>
        ) : null}
        {error ? <p className="text-danger mt-2 mb-0">{error}</p> : null}
      </Offcanvas.Body>
    </Offcanvas>
  );
}
