"use client";
import { Alert, Button, messageOf, type Session } from "@fidelizacion/ui";
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { api } from "./api";
import { setCurrentBusiness } from "./preferences";

export interface PublicConfig {
  turnstileKey: string;
  vapidKey: string;
}

interface Value {
  config: PublicConfig;
  session: Session | null | undefined;
  refresh: () => Promise<void>;
  leave: () => Promise<void>;
}

const Context = createContext<Value | null>(null);

export function useSession(): Value {
  const value = useContext(Context);
  if (!value) throw new Error("SessionProvider");
  return value;
}

export function SessionProvider({
  config,
  children,
}: {
  config: PublicConfig;
  children: ReactNode;
}) {
  const [session, setSession] = useState<Session | null | undefined>(undefined);
  const [error, setError] = useState<string | null>(null);
  const refresh = useCallback(async () => {
    try {
      setSession(await api.session());
      setError(null);
    } catch (problem) {
      setError(messageOf(problem));
    }
  }, []);
  const leave = useCallback(async () => {
    await api.logout();
    setCurrentBusiness(null);
    setSession(null);
  }, []);
  useEffect(() => {
    void refresh();
    if ("serviceWorker" in navigator) void navigator.serviceWorker.register("/sw.js");
  }, [refresh]);
  const value = useMemo(
    () => ({ config, session, refresh, leave }),
    [config, session, refresh, leave],
  );
  if (error && session === undefined)
    return (
      <main className="page">
        <Alert>{error}</Alert>
        <Button onClick={() => void refresh()}>Volver a intentar</Button>
      </main>
    );
  return <Context value={value}>{children}</Context>;
}
