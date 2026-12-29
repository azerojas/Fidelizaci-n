import "@fidelizacion/ui/styles.css";
import "./app.css";
import { FeedbackProvider } from "@fidelizacion/ui";
import { themeOf } from "@fidelizacion/ui/server";
import type { Metadata, Viewport } from "next";
import { cookies } from "next/headers";
import { connection } from "next/server";
import type { ReactNode } from "react";
import { ConfigProvider } from "@/lib/config";

export const metadata: Metadata = { title: "Panel del negocio", robots: { index: false } };
export const viewport: Viewport = {
  themeColor: "#14253f",
};

export default async function Layout({ children }: { children: ReactNode }) {
  await connection();
  const theme = themeOf((await cookies()).get("fid-theme")?.value);
  const value = {
    turnstileKey: process.env.TURNSTILE_SITE_KEY ?? "",
    customerUrl: process.env.CUSTOMER_URL ?? "http://localhost:3000",
    networkEnabled: process.env.NETWORK_ENABLED === "true",
  };
  return (
    <html lang="es-PE" data-theme={theme}>
      <body>
        <ConfigProvider value={value}>
          <FeedbackProvider>{children}</FeedbackProvider>
        </ConfigProvider>
      </body>
    </html>
  );
}
