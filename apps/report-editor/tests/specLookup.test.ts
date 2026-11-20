import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parse as parseYaml } from "yaml";
import { describe, expect, it } from "vitest";
import { itemSpecYaml } from "../server/src/specLookup.ts";

const fixture = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "fixtures",
  "sample_3_1.yml",
);

describe("itemSpecYaml", () => {
  const spec = parseYaml(readFileSync(fixture, "utf8")) as Record<string, unknown>;

  it("returns the paragraph block for an id", () => {
    const text = itemSpecYaml(spec, "paragraph", "central_legal_instruments");
    expect(text).toContain("id: central_legal_instruments");
    expect(text).toContain("Identify legal instruments.");
  });

  it("returns the table block for an id", () => {
    const text = itemSpecYaml(spec, "table", "sample_table");
    expect(text).toContain("id: sample_table");
    expect(text).toContain("title: Sample table");
  });

  it("accepts a section-prefixed id", () => {
    const text = itemSpecYaml(spec, "paragraph", "3.1:central_actor_mandates");
    expect(text).toContain("id: central_actor_mandates");
  });
});
