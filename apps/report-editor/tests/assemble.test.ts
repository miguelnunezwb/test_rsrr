import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parse as parseYaml } from "yaml";
import { describe, expect, it } from "vitest";
import {
  assembleBody,
  assembleReportMarkdown,
  buildEditArtifact,
  rebuildUsedCitationIds,
  type EditArtifact,
  type SectionSpec,
} from "../shared/assemble.ts";

const dir = path.dirname(fileURLToPath(import.meta.url));

describe("assemble", () => {
  it("maps yaml order to paragraphs and tables", () => {
    const spec = parseYaml(
      fs.readFileSync(path.join(dir, "fixtures/sample_3_1.yml"), "utf8"),
    ) as SectionSpec;
    const edit = JSON.parse(
      fs.readFileSync(path.join(dir, "fixtures/sample_edit.json"), "utf8"),
    ) as EditArtifact;
    const body = assembleBody(spec, edit);
    expect(body).toContain("The ministry is named");
    expect(body.indexOf("DEP defines")).toBeGreaterThan(body.indexOf("ministry is named"));
    expect(body).toContain("**Sample table**");
    expect(body.indexOf("Sample table")).toBeGreaterThan(body.indexOf("DEP defines"));
  });

  it("rebuilds used citation ids in first-appearance order", () => {
    expect(
      rebuildUsedCitationIds([
        "A.[^citation-002] B.[^citation-001]",
        "C.[^citation-002] D.[^web-001]",
      ]),
    ).toEqual(["citation-002", "citation-001"]);
  });

  it("exports the silver edit shape", () => {
    const spec = parseYaml(
      fs.readFileSync(path.join(dir, "fixtures/sample_3_1.yml"), "utf8"),
    ) as SectionSpec;
    const paras = new Map([
      ["central_legal_instruments", "**One.**[^citation-001]"],
      ["central_actor_mandates", "**Two.**[^citation-002]"],
    ]);
    const artifact = buildEditArtifact({
      country: "NE",
      spec,
      paragraphs: paras,
      tables: [
        {
          table_id: "sample_table",
          title: "Sample table",
          position: "after_paragraph:central_actor_mandates",
          markdown: "| A | B |",
        },
      ],
    });
    expect(artifact.section_id).toBe("3.1");
    expect(artifact.used_citation_ids).toEqual(["citation-001", "citation-002"]);
    expect(artifact.sub_sections[0].paragraphs?.[1].paragraph_id).toBe(
      "central_actor_mandates",
    );
  });

  it("builds a download markdown file from stored sections", () => {
    const md = assembleReportMarkdown(
      [
        {
          section_id: "3.1",
          title: "Framework",
          sub_sections: [
            {
              paragraphs: [{ paragraph_id: "central_legal_instruments" }],
              tables: [
                {
                  table_id: "sample_table",
                  title: "Sample table",
                  position: "after_paragraph:central_legal_instruments",
                },
              ],
            },
          ],
        },
      ],
      { central_legal_instruments: "The ministry is named." },
      { sample_table: "| A | B |" },
    );
    expect(md).toContain("## 3.1 Framework");
    expect(md).toContain("The ministry is named.");
    expect(md).toContain("**Sample table**");
  });
});
