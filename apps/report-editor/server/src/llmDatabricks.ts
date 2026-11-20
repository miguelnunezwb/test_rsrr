import { workspaceUrl } from "./paths.ts";
import {
  CLOSING,
  ensureClosing,
  parseModelPayload,
  type LlmClient,
  type LlmMessage,
  type LlmResult,
} from "./llm.ts";

function workspaceHost(): string {
  return workspaceUrl();
}

function endpointName(): string {
  return (
    process.env.SERVING_ENDPOINT ||
    process.env.DATABRICKS_CLAUDE_ENDPOINT ||
    "databricks-claude-sonnet-5-5"
  );
}

async function servingToken(): Promise<string> {
  if (process.env.DATABRICKS_TOKEN) return process.env.DATABRICKS_TOKEN;
  const host = workspaceHost();
  const clientId = process.env.DATABRICKS_CLIENT_ID || "";
  const clientSecret = process.env.DATABRICKS_CLIENT_SECRET || "";
  if (!host || !clientId || !clientSecret) {
    throw new Error("Databricks model credentials are missing.");
  }
  const auth = Buffer.from(`${clientId}:${clientSecret}`).toString("base64");
  const response = await fetch(`${host}/oidc/v1/token`, {
    method: "POST",
    headers: {
      Authorization: `Basic ${auth}`,
      "Content-Type": "application/x-www-form-urlencoded",
    },
    body: "grant_type=client_credentials&scope=all-apis",
  });
  if (!response.ok) {
    throw new Error(`Model OAuth failed: ${response.status}`);
  }
  const data = (await response.json()) as { access_token: string };
  return data.access_token;
}

export function createDatabricksLlm(): LlmClient {
  const configured = Boolean(
    process.env.DATABRICKS_CLIENT_ID || process.env.DATABRICKS_TOKEN,
  );
  return {
    configured,
    webSearchSupported: false,
    async complete(opts): Promise<LlmResult> {
      if (!configured) {
        throw new Error("Databricks model access is not configured.");
      }
      const closingHint = opts.skipClosing
        ? "Return a single JSON object with keys assistant_text and proposed_markdown. proposed_markdown is a markdown paragraph string or null."
        : 'Return a single JSON object with keys assistant_text and proposed_markdown. proposed_markdown is a markdown paragraph string or null. End assistant_text with "What would you like to incorporate?"';
      const messages: LlmMessage[] = [
        ...opts.messages,
        { role: "user", content: closingHint },
      ];
      const host = workspaceHost();
      const name = endpointName();
      const token = await servingToken();
      const response = await fetch(
        `${host}/serving-endpoints/${encodeURIComponent(name)}/invocations`,
        {
          method: "POST",
          headers: {
            Authorization: `Bearer ${token}`,
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            messages: messages.map((m) => ({ role: m.role, content: m.content })),
            max_tokens: 4096,
          }),
        },
      );
      if (!response.ok) {
        const body = await response.text();
        throw new Error(`Claude request failed: ${response.status} ${body}`);
      }
      const payload = (await response.json()) as {
        choices?: Array<{ message?: { content?: string } }>;
      };
      const raw = payload.choices?.[0]?.message?.content || "";
      const parsed = parseModelPayload(raw);
      const assistant = opts.skipClosing
        ? (parsed.assistant_text || "").trim()
        : ensureClosing(parsed.assistant_text || CLOSING);
      return {
        assistant_text: assistant,
        proposed_markdown: parsed.proposed_markdown,
        sources: [],
      };
    },
  };
}
