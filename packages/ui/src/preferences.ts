export type Theme = "auto" | "light" | "dark";

const YEAR = 31_536_000;

export const themeOf = (value: string | undefined): Theme =>
  value === "dark" || value === "auto" ? value : "light";

function remember(name: string, value: string) {
  document.cookie = `${name}=${value}; Path=/; Max-Age=${YEAR}; SameSite=Lax; Secure`;
}

export function setTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme;
  remember("fid-theme", theme);
}

export function setLargeText(large: boolean) {
  if (large) document.documentElement.dataset.text = "large";
  else delete document.documentElement.dataset.text;
  remember("fid-text", large ? "large" : "normal");
}

export const currentTheme = (): Theme => themeOf(document.documentElement.dataset.theme);
export const hasLargeText = () => document.documentElement.dataset.text === "large";
