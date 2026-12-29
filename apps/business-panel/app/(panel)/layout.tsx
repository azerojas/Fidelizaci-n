import type { ReactNode } from "react";
import { Panel } from "@/lib/panel";

export default function Layout({ children }: { children: ReactNode }) {
  return <Panel>{children}</Panel>;
}
