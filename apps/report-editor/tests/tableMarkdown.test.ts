import { describe, expect, it } from "vitest";
import {
  parseTableMarkdown,
  serializeTableMarkdown,
  stripFence,
} from "../shared/tableMarkdown.ts";

const sample = `| Policy Name | Policy type | Priorities |
|---|---|---|
| PTSEF 2020-2022 | Sector plan | • First claim.[^citation-001]<br>• Second claim.[^citation-004] |
| PSEF | Sector plan | A note with a pipe \\| inside |`;

describe("table markdown", () => {
  it("parses headers, bullets, citations, and escaped pipes", () => {
    const grid = parseTableMarkdown(sample);
    expect(grid.headers).toEqual(["Policy Name", "Policy type", "Priorities"]);
    expect(grid.rows).toHaveLength(2);
    expect(grid.rows[0][2]).toContain("[^citation-001]");
    expect(grid.rows[0][2]).toContain("<br>");
    expect(grid.rows[1][2]).toContain("| inside");
  });

  it("round-trips a simple grid", () => {
    const grid = {
      headers: ["A", "B"],
      rows: [["one[^citation-001]", "two"]],
    };
    const md = serializeTableMarkdown(grid);
    expect(parseTableMarkdown(md)).toEqual(grid);
  });

  it("strips markdown fences", () => {
    expect(stripFence("```md\n| A |\n|---|\n| 1 |\n```")).toBe(
      "| A |\n|---|\n| 1 |",
    );
  });
});
