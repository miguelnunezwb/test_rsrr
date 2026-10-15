import { useEffect, useRef } from "react";
import {
  cellHtmlToMarkdown,
  cellMarkdownToHtml,
} from "@shared/tableMarkdown";
import { useCitationUi } from "../state/CitationUi";

export function EditableCell({
  markdown,
  revision,
  onChange,
}: {
  markdown: string;
  revision: number;
  onChange: (markdown: string) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const { show, hide } = useCitationUi();

  useEffect(() => {
    if (!ref.current) return;
    ref.current.innerHTML = cellMarkdownToHtml(markdown);
  }, [markdown, revision]);

  return (
    <div
      ref={ref}
      className="table-cell-editor"
      contentEditable
      suppressContentEditableWarning
      spellCheck={false}
      onBlur={() => {
        if (ref.current) onChange(cellHtmlToMarkdown(ref.current));
      }}
      onClick={(event) => {
        const chip = (event.target as HTMLElement).closest(
          "[data-citation-id]",
        ) as HTMLElement | null;
        if (!chip?.dataset.citationId) return;
        event.preventDefault();
        event.stopPropagation();
        show(chip.dataset.citationId, event.clientX, event.clientY, true);
      }}
      onMouseOver={(event) => {
        const chip = (event.target as HTMLElement).closest(
          "[data-citation-id]",
        ) as HTMLElement | null;
        if (!chip?.dataset.citationId) return;
        show(chip.dataset.citationId, event.clientX, event.clientY, false);
      }}
      onMouseOut={(event) => {
        if ((event.target as HTMLElement).closest("[data-citation-id]")) {
          hide(true);
        }
      }}
    />
  );
}
