import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  globalSetup: "./e2e/global-setup.ts",
  workers: 1,
  fullyParallel: false,
  timeout: 90000,
  expect: { timeout: 15000 },
  outputDir: "../.runtime/browser-results",
  reporter: [
    ["list"],
    ["json", { outputFile: "../.runtime/browser-results/results.json" }],
  ],
  use: {
    actionTimeout: 12000,
    browserName: "chromium",
    headless: true,
    viewport: { width: 1440, height: 1050 },
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
});
