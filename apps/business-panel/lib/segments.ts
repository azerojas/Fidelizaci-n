export const SEGMENTS = [
  ["ALL", "Todos", null, "Cualquiera con tu tarjeta", "0"],
  ["INACTIVE", "No han vuelto", "Días sin venir", "Hace días que no compran", "30"],
  ["BALANCE", "Con saldo para usar", "Saldo mínimo", "Tienen sellos o puntos guardados", "1"],
  ["VISITS", "Más frecuentes", "Compras mínimas", "Compran seguido", "5"],
  ["SPENT", "Los que más gastan", "Gasto mínimo en soles", "Superan un gasto total", "100"],
] as const;

export const startingThreshold = (segment: string) =>
  SEGMENTS.find(([value]) => value === segment)?.[4] ?? "0";

const MOST: Record<string, number> = { INACTIVE: 3650, SPENT: 1_000_000 };

export const mostOf = (segment: string) => MOST[segment] ?? 100_000_000;

export const limitOf = (segment: string, threshold: string) =>
  Math.round(
    Math.min(Math.max(Number(threshold) || 0, 0), mostOf(segment)) *
      (segment === "SPENT" ? 100 : 1),
  );
