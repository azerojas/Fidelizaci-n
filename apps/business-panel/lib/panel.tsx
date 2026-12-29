"use client";
import {
  Alert,
  Button,
  categoryIcon,
  Icon,
  type IconName,
  Loading,
  OfflineBar,
  type Session,
  ThemeButton,
  useAction,
  useLoad,
} from "@fidelizacion/ui";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, type ReactNode, useContext, useEffect, useState } from "react";
import { api } from "./api";
import { useConfig } from "./config";

interface Value {
  session: Session;
  business: { id: string; name: string; category: string };
}

const Context = createContext<Value | null>(null);

export function usePanel(): Value {
  const value = useContext(Context);
  if (!value) throw new Error("Panel");
  return value;
}

type Item = readonly [string, string, IconName];

const GROUPS: readonly (readonly [string, readonly Item[]])[] = [
  [
    "Día a día",
    [
      ["/", "Inicio", "home"],
      ["/pagos", "Pagos", "coins"],
      ["/agenda", "Citas", "calendar"],
      ["/clientes", "Clientes", "people"],
    ],
  ],
  [
    "Para que vuelvan",
    [
      ["/programa", "Mi tarjeta", "card"],
      ["/promociones", "Promociones", "megaphone"],
      ["/opiniones", "Opiniones", "star"],
      ["/red", "Red de negocios", "link"],
    ],
  ],
  [
    "Tu negocio",
    [
      ["/locales", "Locales y QR", "qr"],
      ["/equipo", "Equipo y cajas", "person"],
      ["/seguridad", "Seguridad", "shield"],
    ],
  ],
];

export function Panel({ children }: { children: ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const { networkEnabled } = useConfig();
  const [open, setOpen] = useState(false);
  const { busy, error: problem, run } = useAction();
  const { data, error } = useLoad(async () => {
    const session = await api.session();
    if (!session) return { to: "/entrar" };
    if (session.role === "cashier") return { to: "/caja" };
    return { value: { session, business: await api.get<Value["business"]>("/business") } };
  });
  const to = data && "to" in data ? data.to : undefined;
  useEffect(() => {
    if (to) router.replace(to);
  }, [to, router]);
  useEffect(() => setOpen(false), [path]);
  if (error)
    return (
      <main className="center">
        <Alert>{error}</Alert>
      </main>
    );
  if (!data?.value)
    return (
      <main className="center">
        <Loading />
      </main>
    );
  return (
    <Context value={data.value}>
      <OfflineBar />
      <div className="panel">
        <aside className={open ? "open" : ""}>
          <div>
            <div className="brand">
              <span className="badge">
                <Icon name={categoryIcon(data.value.business.category)} />
              </span>
              <strong>{data.value.business.name}</strong>
              <Button
                tone="plain"
                className="toggle"
                aria-expanded={open}
                onClick={() => setOpen(!open)}
              >
                <Icon name="menu" />
                Menú
              </Button>
            </div>
            <nav aria-label="Principal">
              {GROUPS.map(([title, links]) => (
                <div key={title} className="group">
                  <p>{title}</p>
                  {links
                    .filter(([href]) => href !== "/red" || networkEnabled)
                    .map(([href, text, icon]) => (
                      <Link
                        key={href}
                        href={href}
                        aria-current={path === href ? "page" : undefined}
                      >
                        <Icon name={icon} />
                        {text}
                      </Link>
                    ))}
                </div>
              ))}
              <ThemeButton />
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  void run(async () => {
                    await api.logout();
                    router.replace("/entrar");
                  })
                }
              >
                <Icon name="exit" />
                Cerrar sesión
              </button>
              <Alert>{problem}</Alert>
            </nav>
          </div>
        </aside>
        <main>{children}</main>
        <nav className="dock" aria-label="Día a día">
          {GROUPS[0]![1].map(([href, text, icon]) => (
            <Link key={href} href={href} aria-current={path === href ? "page" : undefined}>
              <Icon name={icon} />
              {text}
            </Link>
          ))}
        </nav>
      </div>
    </Context>
  );
}
