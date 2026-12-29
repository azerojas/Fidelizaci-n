import "@fidelizacion/ui/styles.css";
import "./app.css";
import { FeedbackProvider } from "@fidelizacion/ui";
import { themeOf } from "@fidelizacion/ui/server";
import type { Metadata, Viewport } from "next";
import { cookies } from "next/headers";
import { connection } from "next/server";
import type { ReactNode } from "react";
import { SessionProvider } from "@/lib/session";

export const metadata: Metadata = {
  title: "Mis tarjetas",
  description: "Tus sellos y premios de los negocios donde pagas con Yape o Plin.",
  appleWebApp: { capable: true, title: "Mis tarjetas" },
};
export const viewport: Viewport = {
  themeColor: "#14253f",
  viewportFit: "cover",
};

export default async function Layout({ children }: { children: ReactNode }) {
  await connection();
  const saved = await cookies();
  const large = saved.get("fid-text")?.value === "large";
  const config = {
    turnstileKey: process.env.TURNSTILE_SITE_KEY ?? "",
    vapidKey: process.env.VAPID_PUBLIC_KEY ?? "",
  };
  return (
    <html
      lang="es-PE"
      data-theme={themeOf(saved.get("fid-theme")?.value)}
      data-text={large ? "large" : undefined}
    >
      <body>
        <FeedbackProvider>
          <SessionProvider config={config}>{children}</SessionProvider>
        </FeedbackProvider>
      </body>
    </html>
  );
}
