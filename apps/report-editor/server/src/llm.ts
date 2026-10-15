export type ChatSource = {
  title: string;
  url: string;
  excerpt?: string;
};

export type LlmResult = {
  assistant_text: string;
  proposed_markdown: string | null;
  sources: ChatSource[];
};

export type LlmMessage = {
  role: "system" | "user" | "assistant";
  content: string;
};

export type LlmClient = {
  configured: boolean;
  webSearchSupported: boolean;
  complete(opts: {
    messages: LlmMessage[];
    webSearch?: boolean;
    skipClosing?: boolean;
  }): Promise<LlmResult>;
};

export const CLOSING = "What would you like to incorporate?";

export function ensureClosing(text: string): string {
  const trimmed = text.trim();
  if (trimmed.endsWith(CLOSING)) return trimmed;
  return `${trimmed}\n\n${CLOSING}`;
}

function jsonCandidates(raw: string): string[] {
  const stripped = raw.trim().replace(/^```(?:json)?\s*/i, "").replace(/\s*```$/, "");
  const candidates = [stripped];
  const start = stripped.indexOf("{");
  const end = stripped.lastIndexOf("}");
  if (start >= 0 && end > start) {
    candidates.push(stripped.slice(start, end + 1));
  }
  return candidates;
}

export function parseModelPayload(raw: string): {
  assistant_text: string;
  proposed_markdown: string | null;
} {
  for (const candidate of jsonCandidates(raw)) {
    try {
      const parsed = JSON.parse(candidate) as {
        assistant_text?: string;
        reply?: string;
        proposed_markdown?: string | null;
      };
      if (
        typeof parsed !== "object" ||
        parsed == null ||
        Array.isArray(parsed) ||
        !(parsed.assistant_text || parsed.reply)
      ) {
        continue;
      }
      const assistant = parsed.assistant_text || parsed.reply || "";
      const proposed =
        typeof parsed.proposed_markdown === "string" && parsed.proposed_markdown.trim()
          ? parsed.proposed_markdown
          : null;
      return { assistant_text: assistant, proposed_markdown: proposed };
    } catch {
      continue;
    }
  }
  return { assistant_text: raw, proposed_markdown: null };
}
