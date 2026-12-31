import { createServer } from "node:http";
import { expect, test } from "@playwright/test";
import { type Validation, canCompact } from "../src/lib/api";

test("compact is opt-in for eligible untouched batches only", () => {
  const ready: Validation = {
    status: "ready",
    open_fields: [],
    findings: [],
    compact_review: true,
    reasons: [],
  };
  expect(canCompact("needs_review", ready, 0)).toBe(true);
  for (const [status, drafts, recommended] of [
    ["approved", 0, true],
    ["needs_review", 1, true],
    ["needs_review", 0, false],
  ] as const) {
    expect(canCompact(status, { ...ready, compact_review: recommended }, drafts)).toBe(false);
  }
  expect(canCompact("needs_review", { ...ready, status: "blocked" }, 0)).toBe(false);
  expect(canCompact("needs_review", { ...ready, reasons: ["missing page"] }, 0)).toBe(false);
});

// Run against the production Next build with a local session fixture, independent of the demo database.
test("compact keeps all source pages visible and waits for approval", async ({ page }, info) => {
  test.skip(!info.config.configFile?.endsWith("compact.config.ts"), "Uses isolated API fixtures");
  const session = createServer((req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(
      JSON.stringify(
        req.url === "/api/auth/me"
          ? { email: "operator@example.test", role: "operator" }
          : { provider: "stub", private: false },
      ),
    );
  });
  await new Promise<void>((resolve, reject) =>
    session.once("error", reject).listen(8897, "127.0.0.1", resolve),
  );
  try {
    await page
      .context()
      .addCookies([
        { name: "tradeflow_session", value: "synthetic", url: "http://127.0.0.1:3100" },
      ]);
    const requests: string[] = [];
    await page.route("**/api/batches/**", (route) => {
      const path = new URL(route.request().url()).pathname;
      requests.push(path);
      if (/pages\/\d+$/.test(path))
        return route.fulfill({
          contentType: "image/svg+xml",
          body: '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"/>',
        });
      const responses: Record<string, unknown> = {
        demo: {
          id: "demo",
          status: "needs_review",
          version: 4,
          documents: [
            { id: "one", doc_type: "bill_of_lading", filename: "BL.pdf", mime: "application/pdf" },
          ],
        },
        fields: [
          {
            id: "boxes",
            doc_type: "bill_of_lading",
            key: "container_numbers",
            status: "ok",
            value: ["CSQU3054383"],
            note: "seal 1234",
            page: 1,
            origins: [1, 2],
          },
        ],
        validation: {
          status: "ready",
          compact_review: true,
          open_fields: [],
          findings: [],
          reasons: [],
        },
        pages: [{}, {}],
      };
      return route.fulfill({
        contentType: "application/json",
        body: JSON.stringify(responses[path.split("/").at(-1) ?? ""] ?? null),
      });
    });
    await page.goto("/batches/demo/review");
    await page.getByRole("button", { name: "Use compact review" }).click();
    await expect(page.getByText("seal 1234", { exact: true })).toBeVisible();
    await page
      .getByRole("button", { name: /· page 2/i })
      .first()
      .click();
    await expect.poll(() => requests.some((path) => path.endsWith("/pages/2"))).toBeTruthy();
    await page.getByRole("button", { name: "Show full review" }).click();
    await expect(page.getByRole("textbox")).toBeVisible();
    await page.getByRole("button", { name: "Use compact review" }).click();
    await page.reload();
    await expect(page.getByRole("textbox")).toBeVisible();
    expect(requests.some((path) => path.endsWith("/approve"))).toBe(false);
  } finally {
    session.close();
    session.closeAllConnections();
  }
});
