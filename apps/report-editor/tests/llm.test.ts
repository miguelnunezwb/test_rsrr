import { describe, expect, it } from "vitest";
import { parseModelPayload } from "../server/src/llm.ts";
import { draftsFromSources } from "../server/src/webCitations.ts";

describe("parseModelPayload", () => {
  it("unwraps assistant_text from a JSON object", () => {
    const raw = JSON.stringify({
      assistant_text: "Found a ministry page.",
      proposed_markdown: null,
    });
    const parsed = parseModelPayload(raw);
    expect(parsed.assistant_text).toBe("Found a ministry page.");
    expect(parsed.proposed_markdown).toBeNull();
  });

  it("unwraps JSON even when fences wrap it", () => {
    const parsed = parseModelPayload(
      '```json\n{"assistant_text":"Hello","proposed_markdown":"**Draft.**"}\n```',
    );
    expect(parsed.assistant_text).toBe("Hello");
    expect(parsed.proposed_markdown).toBe("**Draft.**");
  });

  it("keeps markdown prose when the model does not return JSON", () => {
    const prose = "Found a ministry page.\n\nWhat would you like to incorporate?";
    const parsed = parseModelPayload(prose);
    expect(parsed.assistant_text).toBe(prose);
    expect(parsed.proposed_markdown).toBeNull();
  });
});

describe("draftsFromSources", () => {
  it("returns no drafts when there are no URLs", () => {
    expect(draftsFromSources("2.1", [], "A finding.")).toEqual([]);
  });

  it("picks URLs out of finding text", () => {
    const drafts = draftsFromSources(
      "2.1",
      [],
      "See [the ministry page](https://info.education.gouv.ne/organisation-du-men/).",
    );
    expect(drafts).toHaveLength(1);
    expect(drafts[0].source_location).toBe(
      "https://info.education.gouv.ne/organisation-du-men/",
    );
    expect(drafts[0].citation_id).toMatch(/^web-\d{3}$/);
  });
});
