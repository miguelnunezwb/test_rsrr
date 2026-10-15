import { describe, expect, it } from "vitest";
import { loadPrompt, promptExists } from "../server/src/prompts.ts";

describe("prompt registry", () => {
  it("resolves editor prompt ids", () => {
    expect(promptExists("reporting.editor_ai_edit")).toBe(true);
    expect(promptExists("reporting.editor_web_research")).toBe(true);
    expect(promptExists("reporting.editor_web_incorporate")).toBe(true);
    expect(promptExists("reporting.editor_table_ai_edit")).toBe(true);
    const edit = loadPrompt("reporting.editor_ai_edit");
    expect(edit).toContain("What would you like to incorporate?");
    expect(edit).toContain("Shared Narrative Rules");
    const web = loadPrompt("reporting.editor_web_research");
    expect(web).toContain("[^web-001]");
    expect(web).not.toContain("What would you like to incorporate?");
    const incorporate = loadPrompt("reporting.editor_web_incorporate");
    expect(incorporate).toContain("[^web-NNN]");
    expect(incorporate).toContain("proposed_markdown");
    const table = loadPrompt("reporting.editor_table_ai_edit");
    expect(table).toContain("pipe markdown");
  });
});
