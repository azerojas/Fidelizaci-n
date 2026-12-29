"use client";
import { useEffect, useState } from "react";
import { Icon } from "./icons";
import { currentTheme, setTheme } from "./preferences";

const isDark = () => {
  const theme = currentTheme();
  if (theme === "auto") return matchMedia("(prefers-color-scheme: dark)").matches;
  return theme === "dark";
};

export function ThemeButton({ className }: { className?: string }) {
  const [dark, setDark] = useState(false);
  useEffect(() => setDark(isDark()), []);
  return (
    <button
      type="button"
      className={className}
      onClick={() => {
        setTheme(dark ? "light" : "dark");
        setDark(!dark);
      }}
    >
      <Icon name={dark ? "sun" : "moon"} />
      {dark ? "Usar colores claros" : "Usar colores oscuros"}
    </button>
  );
}
