import { describe, expect, it } from "vitest";
import { lookupCitation } from "../shared/citationLookup.ts";

const rows = [
  {
    citation_id: "citation-001",
    section_id: "3.1",
    original_excerpt: "SNIES attributions",
  },
  {
    citation_id: "citation-001",
    section_id: "5.2",
    original_excerpt: "No needs assessment",
  },
];

describe("lookupCitation", () => {
  it("returns the excerpt for the current section", () => {
    expect(lookupCitation(rows, "citation-001", "3.1")?.original_excerpt).toBe(
      "SNIES attributions",
    );
    expect(lookupCitation(rows, "citation-001", "5.2")?.original_excerpt).toBe(
      "No needs assessment",
    );
  });

  it("does not fall back to another section when the id is reused", () => {
    expect(lookupCitation(rows, "citation-001")).toBeUndefined();
    expect(lookupCitation(rows, "citation-001", "4.1")).toBeUndefined();
  });
});
