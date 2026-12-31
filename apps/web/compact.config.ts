import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  testMatch: "compact.spec.ts",
  workers: 1,
  use: { channel: "chrome", baseURL: "http://127.0.0.1:3100" },
  webServer: {
    command: "node_modules/.bin/next start -H 127.0.0.1 -p 3100",
    env: { INTERNAL_API_URL: "http://127.0.0.1:8897" },
    url: "http://127.0.0.1:3100/sign-in",
  },
});
