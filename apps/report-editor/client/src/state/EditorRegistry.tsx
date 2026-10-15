import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useRef,
  type ReactNode,
} from "react";

type Registry = {
  setMarkdown: (paragraphId: string, markdown: string) => void;
  getAll: () => Record<string, string>;
  get: (paragraphId: string) => string;
  registerApplier: (paragraphId: string, fn: (markdown: string) => void) => () => void;
  applyMarkdown: (paragraphId: string, markdown: string) => void;
  setTableMarkdown: (tableId: string, markdown: string) => void;
  getAllTables: () => Record<string, string>;
  getTable: (tableId: string) => string;
  registerTableApplier: (
    tableId: string,
    fn: (markdown: string) => void,
  ) => () => void;
  applyTableMarkdown: (tableId: string, markdown: string) => void;
};

const Ctx = createContext<Registry | null>(null);

export function EditorRegistryProvider({ children }: { children: ReactNode }) {
  const markdownRef = useRef<Record<string, string>>({});
  const appliers = useRef<Record<string, (markdown: string) => void>>({});
  const tableRef = useRef<Record<string, string>>({});
  const tableAppliers = useRef<Record<string, (markdown: string) => void>>({});

  const setMarkdown = useCallback((paragraphId: string, markdown: string) => {
    markdownRef.current[paragraphId] = markdown;
  }, []);

  const getAll = useCallback(() => ({ ...markdownRef.current }), []);
  const get = useCallback(
    (paragraphId: string) => markdownRef.current[paragraphId] || "",
    [],
  );

  const registerApplier = useCallback(
    (paragraphId: string, fn: (markdown: string) => void) => {
      appliers.current[paragraphId] = fn;
      return () => {
        delete appliers.current[paragraphId];
      };
    },
    [],
  );

  const applyMarkdown = useCallback((paragraphId: string, markdown: string) => {
    markdownRef.current[paragraphId] = markdown;
    appliers.current[paragraphId]?.(markdown);
  }, []);

  const setTableMarkdown = useCallback((tableId: string, markdown: string) => {
    tableRef.current[tableId] = markdown;
  }, []);

  const getAllTables = useCallback(() => ({ ...tableRef.current }), []);
  const getTable = useCallback(
    (tableId: string) => tableRef.current[tableId] || "",
    [],
  );

  const registerTableApplier = useCallback(
    (tableId: string, fn: (markdown: string) => void) => {
      tableAppliers.current[tableId] = fn;
      return () => {
        delete tableAppliers.current[tableId];
      };
    },
    [],
  );

  const applyTableMarkdown = useCallback((tableId: string, markdown: string) => {
    tableRef.current[tableId] = markdown;
    tableAppliers.current[tableId]?.(markdown);
  }, []);

  const value = useMemo(
    () => ({
      setMarkdown,
      getAll,
      get,
      registerApplier,
      applyMarkdown,
      setTableMarkdown,
      getAllTables,
      getTable,
      registerTableApplier,
      applyTableMarkdown,
    }),
    [
      setMarkdown,
      getAll,
      get,
      registerApplier,
      applyMarkdown,
      setTableMarkdown,
      getAllTables,
      getTable,
      registerTableApplier,
      applyTableMarkdown,
    ],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useEditorRegistry(): Registry {
  const value = useContext(Ctx);
  if (!value) throw new Error("EditorRegistryProvider is missing");
  return value;
}
