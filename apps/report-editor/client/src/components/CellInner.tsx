import { parseReportMarkdown } from "@shared/markdownCitations";
import { CitationChipButton } from "./CitationChipButton";

export function CellInner({ markdown }: { markdown: string }) {
  const lines = markdown.split(/<br\s*\/?>/i);
  return (
    <>
      {lines.map((line, index) => {
        const bullet = /^\s*•\s*/.test(line);
        const body = bullet ? line.replace(/^\s*•\s*/, "") : line;
        const tokens = parseReportMarkdown(body);
        return (
          <div key={index} className={bullet ? "cell-bullet" : "cell-line"}>
            {tokens.map((token, tokenIndex) => {
              if (token.type === "citation") {
                return (
                  <CitationChipButton
                    key={tokenIndex}
                    citationId={token.citationId}
                  />
                );
              }
              if (token.bold) {
                return <strong key={tokenIndex}>{token.text}</strong>;
              }
              return <span key={tokenIndex}>{token.text}</span>;
            })}
          </div>
        );
      })}
    </>
  );
}
