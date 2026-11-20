import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { lookupCitation } from "@shared/citationLookup";
import type { Citation } from "../types";

type OpenState = {
  citationId: string;
  x: number;
  y: number;
  sticky: boolean;
} | null;

type CitationUi = {
  open: OpenState;
  show: (citationId: string, x: number, y: number, sticky: boolean) => void;
  hide: (onlyHover?: boolean) => void;
  lookup: (citationId: string) => Citation | undefined;
  registerCitations: (rows: Citation[]) => void;
};

const Ctx = createContext<CitationUi | null>(null);

export function CitationUiProvider({
  citations,
  sectionId,
  children,
}: {
  citations: Citation[];
  sectionId?: string;
  children: ReactNode;
}) {
  const [open, setOpen] = useState<OpenState>(null);
  const [extra, setExtra] = useState<Citation[]>([]);
  const rows = useMemo(() => [...citations, ...extra], [citations, extra]);

  useEffect(() => {
    setOpen(null);
  }, [sectionId]);

  const show = useCallback(
    (citationId: string, x: number, y: number, sticky: boolean) => {
      setOpen({ citationId, x, y, sticky });
    },
    [],
  );

  const hide = useCallback((onlyHover = false) => {
    setOpen((cur) => {
      if (!cur) return cur;
      if (onlyHover && cur.sticky) return cur;
      return null;
    });
  }, []);

  const lookup = useCallback(
    (citationId: string) => lookupCitation(rows, citationId, sectionId),
    [rows, sectionId],
  );

  const registerCitations = useCallback((incoming: Citation[]) => {
    if (!incoming.length) return;
    setExtra((cur) => {
      const map = new Map(
        cur.map((c) => [`${c.section_id || ""}::${c.citation_id}`, c]),
      );
      for (const row of incoming) {
        map.set(`${row.section_id || ""}::${row.citation_id}`, row);
      }
      return [...map.values()];
    });
  }, []);

  const value = useMemo(
    () => ({ open, show, hide, lookup, registerCitations }),
    [open, show, hide, lookup, registerCitations],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useCitationUi(): CitationUi {
  const value = useContext(Ctx);
  if (!value) throw new Error("CitationUiProvider is missing");
  return value;
}
