import type {
  ChatKind,
  Citation,
  IncorporateHow,
  ReportResponse,
  ReportVersionDetail,
  ReportVersionSummary,
  ResearchNote,
} from "./types";

export async function fetchReport(country: string): Promise<ReportResponse> {
  const res = await fetch(`/api/reports/${country}`);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.error || `Failed to load report (${res.status})`);
  }
  return res.json();
}

export async function fetchVersion(
  country: string,
  versionId: string,
): Promise<ReportVersionDetail> {
  const res = await fetch(
    `/api/reports/${country}/versions/${encodeURIComponent(versionId)}`,
  );
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.error || "Failed to load version");
  return body as ReportVersionDetail;
}

export async function saveVersion(
  country: string,
  paragraphs: Record<string, string>,
  tables: Record<string, string>,
): Promise<ReportVersionSummary> {
  const res = await fetch(`/api/reports/${country}/versions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ paragraphs, tables }),
  });
  const body = await res.json();
  if (!res.ok) throw new Error(body.error || "Could not save version");
  return body as ReportVersionSummary;
}

export async function exportReport(
  country: string,
  paragraphs: Record<string, string>,
  tables: Record<string, string>,
): Promise<{ files: string[] }> {
  const res = await fetch(`/api/reports/${country}/export`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ paragraphs, tables }),
  });
  const body = await res.json();
  if (!res.ok) throw new Error(body.error || "Export failed");
  return body;
}

async function postChat(
  url: string,
  body: Record<string, unknown>,
) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const payload = await res.json();
  if (!res.ok) throw new Error(payload.error || "Chat failed");
  return payload as {
    sessionId: string;
    messageId?: string;
    assistant_text: string;
    sources: Array<{ title: string; url: string }>;
    proposal: { id: string; proposed_markdown: string; status: string } | null;
  };
}

export async function sendChat(opts: {
  paragraphId: string;
  kind: ChatKind;
  message: string;
  currentMarkdown: string;
  sessionId?: string;
}) {
  return postChat(`/api/paragraphs/${opts.paragraphId}/chat`, {
    kind: opts.kind,
    message: opts.message,
    currentMarkdown: opts.currentMarkdown,
    sessionId: opts.sessionId,
  });
}

export async function sendTableChat(opts: {
  tableId: string;
  message: string;
  currentMarkdown: string;
  sessionId?: string;
}) {
  return postChat(`/api/tables/${opts.tableId}/chat`, {
    message: opts.message,
    currentMarkdown: opts.currentMarkdown,
    sessionId: opts.sessionId,
  });
}

export async function applyProposal(targetId: string, proposalId: string, table = false) {
  const base = table ? "tables" : "paragraphs";
  const res = await fetch(
    `/api/${base}/${targetId}/proposals/${proposalId}/apply`,
    { method: "POST" },
  );
  const body = await res.json();
  if (!res.ok) throw new Error(body.error || "Apply failed");
  return body as {
    proposed_markdown: string;
    citations?: Citation[];
    research_note_id?: string | null;
  };
}

export async function incorporateParagraph(opts: {
  paragraphId: string;
  currentMarkdown: string;
  finding: string;
  sources: Array<{ title: string; url: string }>;
  how: IncorporateHow;
  notes: string;
  sessionId?: string;
  researchNoteId?: string;
}) {
  const res = await fetch(`/api/paragraphs/${opts.paragraphId}/incorporate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      currentMarkdown: opts.currentMarkdown,
      finding: opts.finding,
      sources: opts.sources,
      how: opts.how,
      notes: opts.notes,
      sessionId: opts.sessionId,
      researchNoteId: opts.researchNoteId,
    }),
  });
  const body = await res.json();
  if (!res.ok) throw new Error(body.error || "Incorporate failed");
  return body as {
    sessionId: string;
    assistant_text: string;
    sources: Array<{ title: string; url: string }>;
    proposal: { id: string; proposed_markdown: string; status: string } | null;
  };
}

export async function saveResearchNote(opts: {
  paragraphId: string;
  finding: string;
  notes: string;
  sources: Array<{ title: string; url: string }>;
  messageId?: string;
}): Promise<ResearchNote> {
  const res = await fetch(`/api/paragraphs/${opts.paragraphId}/research`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      finding: opts.finding,
      notes: opts.notes,
      sources: opts.sources,
      messageId: opts.messageId,
    }),
  });
  const body = await res.json();
  if (!res.ok) throw new Error(body.error || "Save failed");
  return body as ResearchNote;
}

export async function deleteResearchNotes(paragraphId?: string): Promise<void> {
  const url = paragraphId
    ? `/api/paragraphs/${paragraphId}/research`
    : "/api/research";
  const res = await fetch(url, { method: "DELETE" });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.error || "Could not delete saved research.");
  }
}

export async function discardProposal(
  targetId: string,
  proposalId: string,
  table = false,
) {
  const base = table ? "tables" : "paragraphs";
  await fetch(`/api/${base}/${targetId}/proposals/${proposalId}/discard`, {
    method: "POST",
  });
}
