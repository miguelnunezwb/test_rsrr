import { describe, expect, it } from "vitest";
import {
  collectCitationIds,
  findMalformedCitations,
  goldNoteLinksToMarkers,
  parseReportMarkdown,
  serializeReportMarkdown,
} from "../shared/markdownCitations.ts";
import { citationsInSentenceAt, sentenceAt } from "../shared/sentenceCitations.ts";

describe("markdown citations", () => {
  it("round-trips bold and repeated markers", () => {
    const md =
      "**The ministry is named in an order.**[^citation-001] Another claim.[^citation-001] Later.[^citation-002]";
    const tokens = parseReportMarkdown(md);
    expect(serializeReportMarkdown(tokens)).toBe(md);
    expect(collectCitationIds(md)).toEqual(["citation-001", "citation-002"]);
  });

  it("flags malformed ids", () => {
    expect(findMalformedCitations("Bad [^citation-1] and [^citation-0001]")).toEqual([
      "[^citation-1]",
      "[^citation-0001]",
    ]);
  });

  it("converts gold note links", () => {
    expect(goldNoteLinksToMarkers("Claim.[1](#note-citation-004)")).toBe(
      "Claim.[^citation-004]",
    );
  });
});

describe("sentence citations", () => {
  const text =
    "First sentence.[^citation-001] Second sentence has none. Third.[^citation-002][^citation-003]";

  it("finds the citation at the end of the first sentence", () => {
    const sentence = sentenceAt(text, 3);
    expect(sentence?.text.startsWith("First")).toBe(true);
    expect(citationsInSentenceAt(text, 3)).toEqual(["citation-001"]);
  });

  it("returns no citations for an uncited sentence", () => {
    const offset = text.indexOf("Second");
    expect(citationsInSentenceAt(text, offset + 2)).toEqual([]);
  });
});
