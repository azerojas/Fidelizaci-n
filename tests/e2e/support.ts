import { execFileSync } from "node:child_process";
import {
  createHash,
  createHmac,
  generateKeyPairSync,
  type KeyObject,
  randomInt,
  randomUUID,
  sign,
} from "node:crypto";
import { expect, type Page } from "@playwright/test";
import jsQR from "jsqr";

export const PWA = "http://localhost:3000";
export const PANEL = "http://localhost:3001";
export const phone = () => `9${String(randomInt(10 ** 8)).padStart(8, "0")}`;
export const email = () => `${randomUUID().slice(0, 12)}@ejemplo.pe`;

export async function received(recipient: string, seen = 0): Promise<string> {
  const pattern = new RegExp(`${recipient.replaceAll("+", "\\+")}: .*? es (\\d+)\\.`, "g");
  for (let attempt = 0; attempt < 40; attempt++) {
    const args = ["compose", "logs", "backend", "--no-log-prefix", "--tail", "1000"];
    const found = [...execFileSync("docker", args, { encoding: "utf8" }).matchAll(pattern)];
    if (found.length > seen) return found.at(-1)![1]!;
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error(`Sin código para ${recipient}`);
}

export function totp(secret: string): string {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  const bits = [...secret].map((c) => alphabet.indexOf(c).toString(2).padStart(5, "0")).join("");
  const bytes = bits.match(/.{8}/g)!.map((byte) => Number.parseInt(byte, 2));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30_000)));
  const digest = createHmac("sha1", Buffer.from(bytes)).update(counter).digest();
  const value = digest.readUInt32BE(digest[19]! & 15) & 0x7fffffff;
  return String(value % 1_000_000).padStart(6, "0");
}

export async function readQr(page: Page, label: string | RegExp): Promise<string> {
  const image = page.getByRole("img", { name: label });
  await expect(image).toBeVisible();
  const png = (await image.screenshot()).toString("base64");
  const { data, width, height } = await page.evaluate(async (source) => {
    const bytes = Uint8Array.from(atob(source), (item) => item.charCodeAt(0));
    const bitmap = await createImageBitmap(new Blob([bytes], { type: "image/png" }));
    const canvas = document.createElement("canvas");
    canvas.width = bitmap.width;
    canvas.height = bitmap.height;
    const context = canvas.getContext("2d")!;
    context.drawImage(bitmap, 0, 0);
    const pixels = context.getImageData(0, 0, bitmap.width, bitmap.height);
    return { data: [...pixels.data], width: bitmap.width, height: bitmap.height };
  }, png);
  const found = jsQR(new Uint8ClampedArray(data), width, height);
  if (!found) throw new Error("QR ilegible");
  return found.data;
}

export class Phone {
  private readonly key: KeyObject;
  private readonly publicKey: string;
  private id = "";

  constructor() {
    const pair = generateKeyPairSync("ec", { namedCurve: "P-256" });
    this.key = pair.privateKey;
    this.publicKey = pair.publicKey.export({ type: "spki", format: "pem" }).toString();
  }

  async pair(code: string): Promise<void> {
    const response = await fetch(`${PANEL}/api/v1/devices/pair`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code, public_key: this.publicKey }),
    });
    expect(response.status).toBe(200);
    this.id = ((await response.json()) as { device_id: string }).device_id;
  }

  async report(cents: number, external = randomUUID()): Promise<string[]> {
    const payment = {
      external_id: external,
      wallet: "yape",
      amount_cents: cents,
      occurred_at: new Date().toISOString(),
      payer_name: "Cliente Prueba",
    };
    const body = JSON.stringify({ payments: [payment] });
    const timestamp = String(Math.floor(Date.now() / 1000));
    const nonce = randomUUID();
    const digest = createHash("sha256").update(body).digest("hex");
    const signature = sign("sha256", Buffer.from(`${timestamp}\n${nonce}\n${digest}`), this.key);
    const response = await fetch(`${PANEL}/api/v1/devices/payments`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Device-Id": this.id,
        "X-Timestamp": timestamp,
        "X-Nonce": nonce,
        "X-Signature": signature.toString("base64"),
      },
      body,
    });
    expect(response.status, await response.clone().text()).toBe(200);
    return ((await response.json()) as { results: string[] }).results;
  }
}
