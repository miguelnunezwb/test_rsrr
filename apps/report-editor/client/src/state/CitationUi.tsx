import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";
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
  children,
}: {
  citations: Citation[];
  children: ReactNode;
}) {
  const [open, setOpen] = useState<OpenState>(null);
  const [extra, setExtra] = useState<Citation[]>([]);
  const byId = useMemo(() => {
    const map = new Map<string, Citation>();
    for (const c of citations) map.set(c.citation_id, c);
    for (const c of extra) map.set(c.citation_id, c);
    return map;
  }, [citations, extra]);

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
    (citationId: string) => byId.get(citationId),
    [byId],
  );

  const registerCitations = useCallback((rows: Citation[]) => {
    if (!rows.length) return;
    setExtra((cur) => {
      const map = new Map(cur.map((c) => [c.citation_id, c]));
      for (const row of rows) map.set(row.citation_id, row);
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
