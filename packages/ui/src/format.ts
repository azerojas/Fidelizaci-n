const soles = new Intl.NumberFormat("es-PE", { style: "currency", currency: "PEN" });
const zone = "America/Lima";
const longDay = new Intl.DateTimeFormat("es-PE", {
  weekday: "long",
  day: "numeric",
  month: "long",
  timeZone: zone,
});
const shortDay = new Intl.DateTimeFormat("es-PE", {
  weekday: "short",
  day: "numeric",
  timeZone: zone,
});
const shortDate = new Intl.DateTimeFormat("es-PE", {
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});
const time = new Intl.DateTimeFormat("es-PE", {
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
  timeZone: zone,
});
const isoDay = new Intl.DateTimeFormat("en-CA", { timeZone: zone });

export const money = (cents: number) => soles.format(cents / 100);
export const formatTime = (value: string) => time.format(new Date(value));
export const limaDay = (offset = 0) => isoDay.format(new Date(Date.now() + offset * 86_400_000));

export function formatDay(value: string): string {
  const day = isoDay.format(new Date(value));
  if (day === limaDay()) return "hoy";
  if (day === limaDay(1)) return "mañana";
  if (day === limaDay(-1)) return "ayer";
  return longDay.format(new Date(value)).replace(",", "");
}

export const formatDateTime = (value: string) => `${formatDay(value)}, ${formatTime(value)}`;
export const formatShortDay = (value: string) => shortDay.format(new Date(value)).replace(",", "");
export const formatShortDate = (day: string) => shortDate.format(new Date(day)).replace(".", "");
export const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

export const shortId = (id: string) => id.slice(-6).toUpperCase();

export function parseCents(raw: string): number | null {
  const match = /^(\d{1,6})(?:[.,](\d{1,2}))?$/.exec(raw.trim());
  if (!match) return null;
  const cents = Number(match[1]) * 100 + Number((match[2] ?? "").padEnd(2, "0"));
  return cents > 0 ? cents : null;
}

export const optionalCents = (raw: string) =>
  /^0*(?:[.,]0{0,2})?$/.test(raw.trim()) ? 0 : parseCents(raw);

export function balanceText(kind: "STAMPS" | "POINTS" | "CASHBACK", amount: number): string {
  if (kind === "CASHBACK") return money(amount);
  const [one, many] = kind === "STAMPS" ? ["sello", "sellos"] : ["punto", "puntos"];
  return `${amount.toLocaleString("es-PE")} ${amount === 1 ? one : many}`;
}
