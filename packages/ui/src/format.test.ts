import assert from "node:assert/strict";
import { test } from "node:test";
import {
  balanceText,
  formatDateTime,
  formatDay,
  limaDay,
  optionalCents,
  parseCents,
} from "./format.ts";
import { type CardData, extraStamps, progressText } from "./progress.ts";
import { qrKind } from "./tokens.ts";

test("convierte montos sin decimales flotantes", () => {
  assert.equal(parseCents("12"), 1200);
  assert.equal(parseCents("12.5"), 1250);
  assert.equal(parseCents("0,29"), 29);
  assert.equal(parseCents("1.005"), null);
  assert.equal(parseCents("0"), null);
  assert.equal(parseCents("-3"), null);
  assert.equal(parseCents("12abc"), null);
});

test("un monto opcional acepta vacío y cero", () => {
  for (const raw of ["", " ", "0", "0.00", "0,0"]) assert.equal(optionalCents(raw), 0);
  assert.equal(optionalCents("0.50"), 50);
  assert.equal(optionalCents("-1"), null);
  assert.equal(optionalCents("nada"), null);
});

test("nombra los saldos en singular y plural", () => {
  assert.equal(balanceText("STAMPS", 1), "1 sello");
  assert.equal(balanceText("POINTS", 2), "2 puntos");
});

test("distingue el tipo de QR", () => {
  const token = (aud: string) => `x.${btoa(JSON.stringify({ aud })).replaceAll("=", "")}.y`;
  assert.equal(qrKind(token("loyalty-qr-card")), "card");
  assert.equal(qrKind(token("loyalty-qr-network")), "network");
  assert.equal(qrKind(token("fidelizacion")), "unknown");
  assert.equal(qrKind("https://ejemplo.pe/n/1"), "unknown");
});

const card = (balance: number, kind: CardData["kind"] = "STAMPS"): CardData => ({
  account_id: "a",
  tenant_id: "t",
  program_name: "Café",
  kind,
  balance,
  rewards: [
    { id: "2", name: "Café gratis", cost: 8, available: balance >= 8 },
    { id: "1", name: "Galleta", cost: 4, available: balance >= 4 },
  ],
});

test("dice cuánto falta en singular, plural y completo", () => {
  assert.equal(progressText(card(5)), "Te faltan 3 sellos para Café gratis");
  assert.equal(progressText(card(7)), "Te falta 1 sello para Café gratis");
  assert.equal(progressText(card(3)), "Te falta 1 sello para Galleta");
  assert.equal(progressText(card(8)), "Completaste tu tarjeta. Tienes Café gratis.");
  assert.equal(progressText({ ...card(2), rewards: [] }), "Tienes 2 sellos");
  assert.equal(extraStamps(card(10)), 2);
  assert.equal(extraStamps(card(10, "POINTS")), 0);
});

test("nombra hoy y mañana y usa hora de 24 horas en Lima", () => {
  assert.equal(formatDay(`${limaDay()}T12:00:00-05:00`), "hoy");
  assert.equal(formatDateTime(`${limaDay(1)}T15:00:00-05:00`), "mañana, 15:00");
  assert.equal(formatDateTime("2027-01-05T10:00:00-05:00"), "martes 5 de enero, 10:00");
});
