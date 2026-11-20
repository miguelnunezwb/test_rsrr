import type {
  ChatKind,
  Citation,
  CommentItem,
  IncorporateHow,
  ReportResponse,
  ReportVersionDetail,
  ReportVersionSummary,
  ResearchNote,
  SpecEditRequest,
} from "./types";

export async function fetchReports(): Promise<
  Array<{ id: string; country_code: string; title: string }>
> {
  const res = await fetch("/api/reports");
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.error || "Failed to list reports");
  return body.reports || [];
}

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
  copyCommentsFrom?: string | null,
): Promise<ReportVersionSummary> {
  const res = await fetch(`/api/reports/${country}/versions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ paragraphs, tables, copyCommentsFrom }),
  });
  const body = await res.json();
  if (!res.ok) throw new Error(body.error || "Could not save version");
  return body as ReportVersionSummary;
}

export async function saveDraft(
  country: string,
  paragraphs: Record<string, string>,
  tables: Record<string, string>,
  loadedVersionId?: string | null,
): Promise<void> {
  const res = await fetch(`/api/reports/${country}/draft`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ paragraphs, tables, loadedVersionId }),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.error || "Could not save draft");
  }
}

export async function downloadMarkdown(
  country: string,
  paragraphs: Record<string, string>,
  tables: Record<string, string>,
): Promise<void> {
  const res = await fetch(`/api/reports/${country}/export`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ paragraphs, tables }),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.error || "Export failed");
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${country}_report.md`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export async function fetchComments(
  country: string,
  versionId: string,
): Promise<CommentItem[]> {
  const res = await fetch(
    `/api/reports/${country}/versions/${encodeURIComponent(versionId)}/comments`,
  );
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.error || "Failed to load comments");
  return (body.comments || []) as CommentItem[];
}

export async function addComment(opts: {
  country: string;
  versionId: string;
  paragraphId: string;
  body: string;
  quote: string;
}): Promise<CommentItem> {
  const res = await fetch(
    `/api/reports/${opts.country}/versions/${encodeURIComponent(opts.versionId)}/comments`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        paragraphId: opts.paragraphId,
        body: opts.body,
        quote: opts.quote,
      }),
    },
  );
  const body = await res.json();
  if (!res.ok) throw new Error(body.error || "Could not add comment");
  return body as CommentItem;
}

export async function replyComment(id: string, body: string): Promise<CommentItem> {
  const res = await fetch(`/api/comments/${id}/replies`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ body }),
  });
  const payload = await res.json();
  if (!res.ok) throw new Error(payload.error || "Could not reply");
  return payload as CommentItem;
}

export async function resolveComment(id: string): Promise<void> {
  const res = await fetch(`/api/comments/${id}/resolve`, { method: "POST" });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.error || "Could not resolve");
  }
}

export async function reopenComment(id: string): Promise<void> {
  const res = await fetch(`/api/comments/${id}/reopen`, { method: "POST" });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.error || "Could not re-open");
  }
}

async function postChat(url: string, body: Record<string, unknown>) {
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

export async function fetchSpec(
  country: string,
  targetType: "paragraph" | "table",
  targetId: string,
): Promise<string> {
  const params = new URLSearchParams({ targetType, targetId });
  const res = await fetch(`/api/reports/${country}/spec?${params.toString()}`);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.error || "Failed to load prompt spec");
  return String(body.yamlText || "");
}

export async function fetchSpecRequests(
  country: string,
  targetType: "paragraph" | "table",
  targetId: string,
): Promise<SpecEditRequest[]> {
  const params = new URLSearchParams({ targetType, targetId });
  const res = await fetch(
    `/api/reports/${country}/spec-requests?${params.toString()}`,
  );
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.error || "Failed to load spec requests");
  return (body.requests || []) as SpecEditRequest[];
}

export async function saveSpecRequest(opts: {
  country: string;
  targetType: "paragraph" | "table";
  targetId: string;
  yamlText: string;
  comment: string;
}): Promise<SpecEditRequest> {
  const res = await fetch(`/api/reports/${opts.country}/spec-requests`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      targetType: opts.targetType,
      targetId: opts.targetId,
      yamlText: opts.yamlText,
      comment: opts.comment,
    }),
  });
  const body = await res.json();
  if (!res.ok) throw new Error(body.error || "Could not save spec request");
  return body as SpecEditRequest;
}
