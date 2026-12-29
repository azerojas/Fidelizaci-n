import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: ".",
  timeout: 300_000,
  expect: { timeout: 15_000 },
  workers: 1,
  reporter: [["list"]],
  use: { locale: "es-PE", timezoneId: "America/Lima", trace: "retain-on-failure" },
});
