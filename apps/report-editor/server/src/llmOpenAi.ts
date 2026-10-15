import OpenAI from "openai";
import {
  CLOSING,
  ensureClosing,
  parseModelPayload,
  type LlmClient,
  type LlmMessage,
  type LlmResult,
} from "./llm.ts";

const MODEL = process.env.OPENAI_MODEL || "gpt-5.5";

function extractOutputText(response: {
  output_text?: string;
  output?: Array<{
    type?: string;
    content?: Array<{ type?: string; text?: string }>;
  }>;
}): string {
  if (response.output_text) return response.output_text;
  const chunks: string[] = [];
  for (const item of response.output || []) {
    for (const part of item.content || []) {
      if (part.text) chunks.push(part.text);
    }
  }
  return chunks.join("\n");
}

function collectWebSources(response: {
  output?: Array<{
    type?: string;
    action?: { query?: string };
    content?: Array<{
      type?: string;
      annotations?: Array<{
        type?: string;
        title?: string;
        url?: string;
      }>;
    }>;
  }>;
}): LlmResult["sources"] {
  const sources: LlmResult["sources"] = [];
  const seen = new Set<string>();
  for (const item of response.output || []) {
    for (const part of item.content || []) {
      for (const ann of part.annotations || []) {
        const url = ann.url;
        if (!url || seen.has(url)) continue;
        seen.add(url);
        sources.push({ title: ann.title || url, url });
      }
    }
  }
  return sources;
}

export function createOpenAiClient(): LlmClient {
  const apiKey = process.env.OPENAI_API_KEY;
  const client = apiKey ? new OpenAI({ apiKey }) : null;
  return {
    configured: Boolean(apiKey),
    webSearchSupported: Boolean(apiKey),
    async complete(opts): Promise<LlmResult> {
      if (!client) {
        throw new Error("OPENAI_API_KEY is not set.");
      }
      const input = opts.messages.map((m) => ({
        role: m.role,
        content: m.content,
      }));
      if (opts.webSearch) {
        const response = await client.responses.create({
          model: MODEL,
          tools: [{ type: "web_search" }],
          input: input as never,
        });
        const text = extractOutputText(response);
        const parsed = parseModelPayload(text);
        const assistant = opts.skipClosing
          ? parsed.assistant_text.trim()
          : ensureClosing(parsed.assistant_text);
        return {
          assistant_text: assistant,
          proposed_markdown: parsed.proposed_markdown,
          sources: collectWebSources(response),
        };
      }
      const closingHint = opts.skipClosing
        ? "Return a single JSON object with keys assistant_text and proposed_markdown. proposed_markdown is a markdown paragraph string or null."
        : 'Return a single JSON object with keys assistant_text and proposed_markdown. proposed_markdown is a markdown paragraph string or null. End assistant_text with "What would you like to incorporate?"';
      const jsonHint: LlmMessage[] = [
        ...opts.messages,
        {
          role: "user",
          content: closingHint,
        },
      ];
      const completion = await client.chat.completions.create({
        model: MODEL,
        response_format: { type: "json_object" },
        messages: jsonHint,
      });
      const raw = completion.choices[0]?.message?.content || "";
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
