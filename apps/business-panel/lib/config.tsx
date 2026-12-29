"use client";
import { createContext, type ReactNode, useContext } from "react";

export interface PublicConfig {
  turnstileKey: string;
  customerUrl: string;
  networkEnabled: boolean;
}

const Context = createContext<PublicConfig>({
  turnstileKey: "",
  customerUrl: "",
  networkEnabled: false,
});

export const useConfig = () => useContext(Context);

export function ConfigProvider({ value, children }: { value: PublicConfig; children: ReactNode }) {
  return <Context value={value}>{children}</Context>;
}
