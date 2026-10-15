import { citationKind, citationNumber } from "@shared/markdownCitations";
import { useCitationUi } from "../state/CitationUi";

export function CitationChipButton({ citationId }: { citationId: string }) {
  const { show, hide } = useCitationUi();
  const kind = citationKind(citationId);
  const num = citationNumber(citationId);
  const label = kind === "web" ? `W${num}` : String(num);
  return (
    <button
      type="button"
      className={`citation-chip ${kind === "web" ? "citation-chip-web" : ""}`}
      data-citation-id={citationId}
      contentEditable={false}
      title="Show source"
      onClick={(event) => {
        event.preventDefault();
        event.stopPropagation();
        show(citationId, event.clientX, event.clientY, true);
      }}
      onMouseEnter={(event) =>
        show(citationId, event.clientX, event.clientY, false)
      }
      onMouseLeave={() => hide(true)}
    >
      {label}
    </button>
  );
}
