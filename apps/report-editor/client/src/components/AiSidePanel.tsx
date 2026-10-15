import { useEffect, useMemo, useRef, useState } from "react";
import { Badge, Button, Card, Form, Offcanvas, Spinner } from "react-bootstrap";
import { marked } from "marked";
import {
  applyProposal,
  discardProposal,
  incorporateParagraph,
  saveResearchNote,
  sendChat,
  sendTableChat,
} from "../api";
import { useCitationUi } from "../state/CitationUi";
import { useEditorRegistry } from "../state/EditorRegistry";
import type { IncorporateHow, ResearchNote } from "../types";
import type { ChatTarget } from "../types";

function unwrapAssistantText(content: string): string {
  const stripped = content
    .trim()
    .replace(/^```(?:json)?\s*/i, "")
    .replace(/\s*```$/, "");
  const tryParse = (raw: string): string | null => {
    try {
      const parsed = JSON.parse(raw) as { assistant_text?: string; reply?: string };
      if (parsed && typeof parsed.assistant_text === "string") {
        return parsed.assistant_text;
      }
      if (parsed && typeof parsed.reply === "string") {
        return parsed.reply;
      }
    } catch {
      return null;
    }
    return null;
  };
  const direct = tryParse(stripped);
  if (direct) return direct;
  const start = stripped.indexOf("{");
  const end = stripped.lastIndexOf("}");
  if (start >= 0 && end > start) {
    const nested = tryParse(stripped.slice(start, end + 1));
    if (nested) return nested;
  }
  const match = stripped.match(
    /"assistant_text"\s*:\s*"([\s\S]*?)"\s*,\s*"proposed_markdown"/,
  );
  if (match) {
    return match[1].replace(/\\n/g, "\n").replace(/\\"/g, '"');
  }
  return content;
}

function AssistantMarkdown({ content }: { content: string }) {
  const html = useMemo(() => {
    return marked.parse(unwrapAssistantText(content), {
      async: false,
      breaks: true,
    }) as string;
  }, [content]);
  return <div className="ai-message" dangerouslySetInnerHTML={{ __html: html }} />;
}

type Message = {
  role: "user" | "assistant";
  content: string;
  sources?: Array<{ title: string; url: string }>;
  messageId?: string;
  actionable?: boolean;
};

const HOW_OPTIONS: Array<{ id: IncorporateHow; label: string }> = [
  { id: "append", label: "Add a sentence at the end" },
  { id: "fold", label: "Fold it into an existing sentence" },
  { id: "rewrite", label: "Rewrite the whole paragraph" },
  { id: "other", label: "Something else" },
];

export function AiSidePanel({
  show,
  target,
  onHide,
  onResearchSaved,
  onResearchUsed,
}: {
  show: boolean;
  target: ChatTarget | null;
  onHide: () => void;
  onResearchSaved?: (paragraphId: string, note: ResearchNote) => void;
  onResearchUsed?: (paragraphId: string, noteId: string) => void;
}) {
  const registry = useEditorRegistry();
  const { registerCitations } = useCitationUi();
  const [input, setInput] = useState("");
  const [sessionId, setSessionId] = useState<string>();
  const [messages, setMessages] = useState<Message[]>([]);
  const [proposal, setProposal] = useState<{
    id: string;
    proposed_markdown: string;
  } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [howOpen, setHowOpen] = useState(false);
  const [howKind, setHowKind] = useState<IncorporateHow>("append");
  const [howNotes, setHowNotes] = useState("");
  const [saveOpen, setSaveOpen] = useState(false);
  const [saveNotes, setSaveNotes] = useState("");
  const [savedNoteId, setSavedNoteId] = useState<string>();
  const requestGen = useRef(0);
  const loadingRef = useRef<HTMLDivElement>(null);

  const targetId =
    target?.type === "paragraph"
      ? target.paragraph.paragraph_id
      : target?.table.table_id;
  const isTable = target?.type === "table";
  const kind = target?.kind;
  const seedNote = target?.type === "paragraph" ? target.researchNote : undefined;
  const title =
    kind === "web_research" ? "Add Web Research" : "Add AI edits";
  const intro =
    kind === "web_research"
      ? "Ask AI to search the web for additional content or clarifying questions."
      : "What would you like AI to change?";
  const findingIndex = messages.reduce(
    (found, m, i) => (m.role === "assistant" && m.actionable ? i : found),
    -1,
  );
  const finding = findingIndex >= 0 ? messages[findingIndex] : undefined;
  const alreadySaved = Boolean(savedNoteId);

  useEffect(() => {
    requestGen.current += 1;
    setInput("");
    setSessionId(undefined);
    setProposal(null);
    setError(null);
    setBusy(false);
    setHowOpen(false);
    setHowKind("append");
    setHowNotes("");
    setSaveOpen(false);
    setSaveNotes(seedNote?.notes || "");
    setSavedNoteId(seedNote?.id);
    if (seedNote) {
      setMessages([
        {
          role: "assistant",
          content: seedNote.finding,
          sources: seedNote.sources,
          actionable: true,
        },
      ]);
    } else {
      setMessages([]);
    }
  }, [targetId, kind, seedNote?.id]);

  useEffect(() => {
    if (busy) {
      loadingRef.current?.scrollIntoView({ block: "nearest" });
    }
  }, [busy]);

  async function onSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!target || !input.trim() || busy) return;
    const gen = requestGen.current;
    setBusy(true);
    setError(null);
    setHowOpen(false);
    setSaveOpen(false);
    const userText = input.trim();
    setMessages((cur) => [...cur, { role: "user", content: userText }]);
    setInput("");
    try {
      const result =
        target.type === "table"
          ? await sendTableChat({
              tableId: target.table.table_id,
              message: userText,
              currentMarkdown: registry.getTable(target.table.table_id),
              sessionId,
            })
          : await sendChat({
              paragraphId: target.paragraph.paragraph_id,
              kind: target.kind,
              message: userText,
              currentMarkdown: registry.get(target.paragraph.paragraph_id),
              sessionId,
            });
      if (gen !== requestGen.current) return;
      setSessionId(result.sessionId);
      setSavedNoteId(undefined);
      setMessages((cur) => [
        ...cur,
        {
          role: "assistant",
          content: result.assistant_text,
          sources: result.sources,
          messageId: result.messageId,
          actionable: target.kind === "web_research",
        },
      ]);
      setProposal(result.proposal);
    } catch (err) {
      if (gen !== requestGen.current) return;
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      if (gen === requestGen.current) setBusy(false);
    }
  }

  async function onDraftEdit() {
    if (!target || target.type !== "paragraph" || !finding || busy) return;
    const gen = requestGen.current;
    setBusy(true);
    setError(null);
    try {
      const result = await incorporateParagraph({
        paragraphId: target.paragraph.paragraph_id,
        currentMarkdown: registry.get(target.paragraph.paragraph_id),
        finding: unwrapAssistantText(finding.content),
        sources: finding.sources || [],
        how: howKind,
        notes: howNotes,
        sessionId,
        researchNoteId: savedNoteId || seedNote?.id,
      });
      if (gen !== requestGen.current) return;
      setSessionId(result.sessionId);
      setHowOpen(false);
      setMessages((cur) => [
        ...cur,
        { role: "assistant", content: result.assistant_text, sources: result.sources },
      ]);
      setProposal(result.proposal);
      if (!result.proposal) {
        setError("The assistant did not propose a paragraph edit.");
      }
    } catch (err) {
      if (gen !== requestGen.current) return;
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      if (gen === requestGen.current) setBusy(false);
    }
  }

  async function onSaveNote() {
    if (!target || target.type !== "paragraph" || !finding || busy) return;
    setBusy(true);
    setError(null);
    try {
      const note = await saveResearchNote({
        paragraphId: target.paragraph.paragraph_id,
        finding: unwrapAssistantText(finding.content),
        notes: saveNotes,
        sources: finding.sources || [],
        messageId: finding.messageId,
      });
      setSavedNoteId(note.id);
      setSaveOpen(false);
      onResearchSaved?.(target.paragraph.paragraph_id, note);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function onApply() {
    if (!target || !proposal || !targetId) return;
    const result = await applyProposal(targetId, proposal.id, isTable);
    if (target.type === "table") {
      registry.applyTableMarkdown(target.table.table_id, result.proposed_markdown);
    } else {
      registry.applyMarkdown(target.paragraph.paragraph_id, result.proposed_markdown);
    }
    if (result.citations?.length) {
      registerCitations(result.citations);
    }
    if (result.research_note_id && target.type === "paragraph") {
      onResearchUsed?.(target.paragraph.paragraph_id, result.research_note_id);
    }
    setProposal(null);
  }

  async function onDiscard() {
    if (!target || !proposal || !targetId) return;
    await discardProposal(targetId, proposal.id, isTable);
    setProposal(null);
    if (kind === "web_research") setHowOpen(true);
  }

  const showWebActions =
    kind === "web_research" &&
    target?.type === "paragraph" &&
    Boolean(finding) &&
    !busy &&
    !proposal;

  return (
    <Offcanvas show={show} onHide={onHide} placement="end" style={{ width: "28rem" }}>
      <Offcanvas.Header closeButton>
        <Offcanvas.Title>{title}</Offcanvas.Title>
      </Offcanvas.Header>
      <Offcanvas.Body>
        <p className="text-muted">{intro}</p>
        {target?.type === "paragraph" ? (
          <p className="small">
            Paragraph: <code>{target.paragraph.paragraph_id}</code>
          </p>
        ) : null}
        {target?.type === "table" ? (
          <p className="small">
            Table: <code>{target.table.table_id}</code>
          </p>
        ) : null}
        {messages.map((m, i) => (
          <Card className="mb-2" key={`${m.role}-${i}`}>
            <Card.Body>
              <div className="small text-muted mb-1">
                {m.role === "user" ? "You" : "Assistant"}
              </div>
              {m.role === "assistant" ? (
                <AssistantMarkdown content={m.content} />
              ) : (
                <div className="ai-proposal">{m.content}</div>
              )}
              {m.sources?.map((s) => (
                <div key={s.url} className="mt-2">
                  <Badge bg="info" className="me-2">
                    Web
                  </Badge>
                  <a href={s.url} target="_blank" rel="noreferrer">
                    {s.title}
                  </a>
                </div>
              ))}
              {seedNote && i === 0 && m.role === "assistant" && seedNote.notes ? (
                <p className="small mt-2 mb-0">
                  <strong>Notes:</strong> {seedNote.notes}
                </p>
              ) : null}
              {showWebActions && i === findingIndex ? (
                <div className="mt-3 d-flex flex-wrap gap-2">
                  {alreadySaved ? <Badge bg="info">Saved</Badge> : null}
                  <Button
                    size="sm"
                    onClick={() => {
                      setHowOpen(true);
                      setSaveOpen(false);
                    }}
                  >
                    Add to paragraph
                  </Button>
                  <Button
                    size="sm"
                    variant="outline-primary"
                    disabled={alreadySaved}
                    onClick={() => {
                      setSaveOpen(true);
                      setHowOpen(false);
                    }}
                  >
                    Save as research
                  </Button>
                </div>
              ) : null}
            </Card.Body>
          </Card>
        ))}
        {howOpen && showWebActions ? (
          <Card className="mb-3">
            <Card.Body>
              <div className="fw-bold mb-2">How should this go into the paragraph?</div>
              {HOW_OPTIONS.map((opt) => (
                <Form.Check
                  key={opt.id}
                  type="radio"
                  id={`how-${opt.id}`}
                  name="how"
                  label={opt.label}
                  checked={howKind === opt.id}
                  onChange={() => setHowKind(opt.id)}
                />
              ))}
              <Form.Control
                className="mt-2"
                as="textarea"
                rows={2}
                value={howNotes}
                onChange={(e) => setHowNotes(e.target.value)}
                placeholder="Tell the editor how"
              />
              <Button className="mt-2" onClick={onDraftEdit} disabled={busy}>
                Draft the edit
              </Button>
            </Card.Body>
          </Card>
        ) : null}
        {saveOpen && showWebActions ? (
          <Card className="mb-3">
            <Card.Body>
              <div className="fw-bold mb-2">Save as research</div>
              <Form.Control
                as="textarea"
                rows={3}
                value={saveNotes}
                onChange={(e) => setSaveNotes(e.target.value)}
                placeholder="Add notes for this finding"
              />
              <Button className="mt-2" onClick={onSaveNote} disabled={busy}>
                Save
              </Button>
            </Card.Body>
          </Card>
        ) : null}
        {proposal ? (
          <Card className="border-primary mb-3">
            <Card.Body>
              <div className="fw-bold mb-2">Proposed revision</div>
              <div className="ai-proposal">{proposal.proposed_markdown}</div>
              <div className="mt-3 d-flex gap-2">
                <Button onClick={onApply}>Apply</Button>
                <Button variant="outline-secondary" onClick={onDiscard}>
                  Discard
                </Button>
              </div>
            </Card.Body>
          </Card>
        ) : null}
        {busy ? (
          <Card className="mb-2" aria-live="polite" ref={loadingRef}>
            <Card.Body className="d-flex align-items-center gap-2 text-muted">
              <Spinner animation="border" size="sm" />
              <span>
                {kind === "web_research" && !howOpen
                  ? "Searching the web. This can take a minute."
                  : "Working on your request."}
              </span>
            </Card.Body>
          </Card>
        ) : null}
        {error ? <div className="text-danger mb-2">{error}</div> : null}
        <Form onSubmit={onSubmit} aria-busy={busy}>
          <Form.Control
            as="textarea"
            rows={3}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={busy ? "Wait for the current reply" : "Type a request"}
            disabled={busy || !target}
            readOnly={busy}
          />
          <Button className="mt-2" type="submit" disabled={busy || !target || !input.trim()}>
            {busy ? "Working..." : "Send"}
          </Button>
        </Form>
      </Offcanvas.Body>
    </Offcanvas>
  );
}
