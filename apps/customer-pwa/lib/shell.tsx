"use client";
import { Icon, type IconName, Loading, OfflineBar, ThemeButton } from "@fidelizacion/ui";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { Login } from "./login";
import { NearReporter } from "./near";
import { useSession } from "./session";

const LINKS: readonly (readonly [string, string, IconName])[] = [
  ["/", "Tarjetas", "card"],
  ["/citas", "Citas", "calendar"],
  ["/avisos", "Avisos", "bell"],
  ["/cuenta", "Cuenta", "person"],
];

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
  const active = (href: string) =>
    href === "/" ? path === "/" || path.startsWith("/pagar") : path.startsWith(href);
  return (
    <>
      <OfflineBar />
      <NearReporter />
      <div className="app">
        <nav className="tabs" aria-label="Principal">
          <p className="wordmark">Mis tarjetas</p>
          <ul>
            {LINKS.map(([href, text, icon]) => (
              <li key={href}>
                <Link href={href} aria-current={active(href) ? "page" : undefined}>
                  <Icon name={icon} />
                  {text}
                </Link>
              </li>
            ))}
          </ul>
          <ThemeButton className="button text" />
        </nav>
        <main className="page">{children}</main>
      </div>
    </>
  );
}
