const DAY = 86_400_000;
const monthName = new Intl.DateTimeFormat("es-PE", {
  month: "long",
  year: "numeric",
  timeZone: "UTC",
});
const fullDay = new Intl.DateTimeFormat("es-PE", { dateStyle: "full", timeZone: "UTC" });
const chosenDay = new Intl.DateTimeFormat("es-PE", {
  weekday: "short",
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

const at = (day: string) => new Date(`${day}T12:00:00Z`);
const iso = (date: Date) => date.toISOString().slice(0, 10);

export const addDays = (day: string, days: number) => iso(new Date(at(day).getTime() + days * DAY));

export function addMonths(day: string, months: number): string {
  const date = at(day);
  const year = date.getUTCFullYear();
  const month = date.getUTCMonth() + months;
  const last = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  return iso(new Date(Date.UTC(year, month, Math.min(date.getUTCDate(), last), 12)));
}

export const weekdayOf = (day: string) => (at(day).getUTCDay() + 6) % 7;

export function monthWeeks(day: string): string[][] {
  const first = `${day.slice(0, 8)}01`;
  const start = addDays(first, -weekdayOf(first));
  return Array.from({ length: 6 }, (_, week) =>
    Array.from({ length: 7 }, (_, index) => addDays(start, week * 7 + index)),
  );
}

export const monthTitle = (day: string) => monthName.format(at(day));
export const dayTitle = (day: string) => fullDay.format(at(day));
export const dayText = (day: string) => chosenDay.format(at(day)).replaceAll(".", "");

export function timesBetween(from: string, to: string, step = 15): string[] {
  const minutes = (value: string) => Number(value.slice(0, 2)) * 60 + Number(value.slice(3, 5));
  const times: string[] = [];
  for (let now = minutes(from); now <= minutes(to); now += step)
    times.push(
      `${String(Math.floor(now / 60)).padStart(2, "0")}:${String(now % 60).padStart(2, "0")}`,
    );
  return times;
}
