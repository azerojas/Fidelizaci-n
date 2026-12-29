import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { COLORS } from "./design.ts";

type Rgb = [number, number, number];

const css = readFileSync(new URL("./styles.css", import.meta.url), "utf8");
const WHITE: Rgb = [255, 255, 255];
const DARK = rgb("#171c26");
const SHEEN = 0.14;

function rgb(hex: string): Rgb {
  const value = Number.parseInt(hex.slice(1), 16);
  return [value >> 16, (value >> 8) & 255, value & 255];
}

function light(color: Rgb): number {
  const [r, g, b] = color.map((part) => {
    const share = part / 255;
    return share <= 0.04045 ? share / 12.92 : ((share + 0.055) / 1.055) ** 2.4;
  }) as Rgb;
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: Rgb, b: Rgb): number {
  const [low, high] = [light(a), light(b)].sort((x, y) => x - y) as [number, number];
  return (high + 0.05) / (low + 0.05);
}

const mix = (base: Rgb, top: Rgb, alpha: number) =>
  base.map((part, index) => part + (top[index]! - part) * alpha) as Rgb;

for (const { value } of COLORS)
  test(`la tarjeta ${value} se lee con cualquier acabado`, () => {
    const block = css.split(`.color-${value} {`)[1]?.split("}")[0] ?? "";
    const part = (name: string) => rgb(new RegExp(`--${name}: (#[0-9a-f]{6})`).exec(block)![1]!);
    const [a, b, glow] = [part("paint-a"), part("paint-b"), part("glow")];
    assert.ok(contrast(glow, DARK) >= 4.5, "icono sobre la celda encendida");
    for (const share of [0, 0.25, 0.5, 0.75, 1]) {
      const paint = mix(a, b, share);
      for (const ground of [paint, mix(paint, WHITE, SHEEN), mix(paint, glow, 0.2)]) {
        assert.ok(contrast(WHITE, ground) >= 4.5, `texto: ${contrast(WHITE, ground).toFixed(2)}`);
        assert.ok(contrast(glow, ground) >= 3, `contador: ${contrast(glow, ground).toFixed(2)}`);
      }
    }
  });
