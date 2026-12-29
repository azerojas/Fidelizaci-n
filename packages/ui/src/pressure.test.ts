import assert from "node:assert/strict";
import { test } from "node:test";
import { mayPoll, noteResponse, spread } from "./pressure.ts";

test("el sondeo espera lo que pide el servidor y cada vez más si sigue lleno", () => {
  noteResponse(200, null, 0);
  assert.equal(mayPoll(0), true);
  noteResponse(503, "5", 0);
  assert.deepEqual([mayPoll(4_999), mayPoll(5_000)], [false, true]);
  noteResponse(503, "1", 5_000);
  noteResponse(503, "1", 5_000);
  assert.deepEqual([mayPoll(12_999), mayPoll(13_000)], [false, true]);
  noteResponse(429, "900", 13_000);
  assert.deepEqual([mayPoll(72_999), mayPoll(73_000)], [false, true]);
  noteResponse(200, null, 73_000);
  noteResponse(503, null, 73_000);
  assert.deepEqual([mayPoll(74_999), mayPoll(75_000)], [false, true]);
});

test("cada pantalla pregunta en un momento distinto", () => {
  assert.equal(spread(10_000, 0), 8_500);
  assert.equal(spread(10_000, 1), 11_500);
});
