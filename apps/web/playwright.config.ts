import { defineConfig } from "@playwright/test";

/** The stack of demo.py with its own empty data, in the Edge that is installed. */
export default defineConfig({
  testDir: "./e2e",
  globalSetup: "./e2e/stack.ts",
  timeout: 90_000,
  expect: { timeout: 20_000 },
  workers: 1,
  forbidOnly: !!process.env.CI,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:3000",
    channel: "msedge",
    actionTimeout: 10_000,
    screenshot: "only-on-failure",
    viewport: { width: 1440, height: 900 },
  },
});
