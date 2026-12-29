export type QrKind = "card" | "redemption" | "network" | "unknown";

const AUDIENCES: Record<string, QrKind> = {
  "loyalty-qr-card": "card",
  "loyalty-qr-redemption": "redemption",
  "loyalty-qr-network": "network",
};

function claimsOf(token: string): { aud?: string; sub?: string } {
  const payload = token.split(".")[1];
  if (!payload) return {};
  try {
    return JSON.parse(atob(payload.replaceAll("-", "+").replaceAll("_", "/")));
  } catch {
    return {};
  }
}

export const qrKind = (token: string): QrKind => AUDIENCES[claimsOf(token).aud ?? ""] ?? "unknown";
export const qrCustomer = (token: string) => claimsOf(token).sub ?? "";
