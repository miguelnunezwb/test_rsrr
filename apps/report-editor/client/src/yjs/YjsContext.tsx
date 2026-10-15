import { HocuspocusProvider } from "@hocuspocus/provider";
import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import type { Doc } from "yjs";

type YjsContextValue = {
  provider: HocuspocusProvider;
  synced: boolean;
};

const YjsContext = createContext<YjsContextValue | null>(null);

export function YjsRoomProvider({
  documentName,
  children,
}: {
  documentName: string;
  children: ReactNode;
}) {
  const provider = useMemo(() => {
    const protocol = window.location.protocol === "https:" ? "wss" : "ws";
    return new HocuspocusProvider({
      url: `${protocol}://${window.location.host}/collaboration`,
      name: documentName,
    });
  }, [documentName]);

  const [synced, setSynced] = useState(false);

  useEffect(() => {
    const onSync = (isSynced: boolean) => setSynced(Boolean(isSynced));
    const onStatus = (event: { status: string }) => {
      if (event.status === "connected") setSynced(true);
    };
    provider.on("synced", onSync);
    provider.on("sync", onSync);
    provider.on("status", onStatus);
    const fallback = window.setTimeout(() => setSynced(true), 800);
    return () => {
      window.clearTimeout(fallback);
      provider.off("synced", onSync);
      provider.off("sync", onSync);
      provider.off("status", onStatus);
      provider.destroy();
    };
  }, [provider]);

  return (
    <YjsContext.Provider value={{ provider, synced }}>
      {children}
    </YjsContext.Provider>
  );
}

export function useYjsRoom(): YjsContextValue {
  const value = useContext(YjsContext);
  if (!value) throw new Error("YjsRoomProvider is missing");
  return value;
}

export function bindProviderFactory(provider: HocuspocusProvider) {
  return (id: string, yjsDocMap: Map<string, Doc>) => {
    yjsDocMap.set(id, provider.document);
    return provider;
  };
}
