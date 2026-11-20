import { describe, expect, it } from "vitest";
import {
  collectCitationIds,
  findMalformedCitations,
  goldNoteLinksToMarkers,
  parseReportMarkdown,
  serializeReportMarkdown,
} from "../shared/markdownCitations.ts";
import {
  citationsForClick,
  citationsInSentenceAt,
  sentenceAt,
  type SentenceToken,
} from "../shared/sentenceCitations.ts";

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

  it("attaches a trailing citation to the sentence it follows", () => {
    const tokens: SentenceToken[] = [
      { type: "text", id: "a", text: "First sentence." },
      { type: "citation", id: "c1", citationId: "citation-001" },
      { type: "text", id: "b", text: " Second sentence." },
      { type: "citation", id: "c2", citationId: "citation-002" },
    ];
    expect(citationsForClick(tokens, "a", 3)).toEqual(["citation-001"]);
    expect(citationsForClick(tokens, "b", 3)).toEqual(["citation-002"]);
  });

  it("returns no citations when the clicked token is missing", () => {
    expect(citationsForClick([], "missing", 0)).toEqual([]);
  });
});
