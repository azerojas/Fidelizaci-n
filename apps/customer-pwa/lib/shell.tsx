"use client";
import { Loading, OfflineBar } from "@fidelizacion/ui";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { Login } from "./login";
import { NearReporter } from "./near";
import { useSession } from "./session";

export function Private({ children }: { children: ReactNode }) {
  const { session } = useSession();
  const path = usePathname();
  if (session === undefined)
    return (
      <main className="page">
        <Loading />
      </main>
    );
  if (session === null) return <Login />;
  return (
    <>
      <OfflineBar />
      <NearReporter />
      <div className="app">
        <main className="page">
          {children}
          <footer>
            {path === "/" ? (
              <Link href="/ajustes">Privacidad y ajustes</Link>
            ) : (
              <Link href="/">{path.startsWith("/n/") ? "Ver mis tarjetas" : "Volver a mi tarjeta"}</Link>
            )}
          </footer>
        </main>
      </div>
    </>
  );
}
