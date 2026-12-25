import path from "node:path";
import { type Page, test as base, expect } from "@playwright/test";

const REPO = path.resolve(__dirname, "../../..");
const SETS = path.join(REPO, "eval/integration_fixtures");

export const HAPPY = {
  "Bill of lading": "CIPL_HappyPath_CDP_01/BL_MAEU-CT-08842.pdf",
  "Packing list": "CIPL_HappyPath_CDP_01/PL_ZSI-2026-0614.pdf",
  "Commercial invoice": "CIPL_HappyPath_CDP_01/Invoice_ZSI-2026-0614.pdf",
};
export const REJECTED = {
  "Bill of lading": "CIPL_Rejected_CDP_01/BL_EGLV560500223104.pdf",
  "Packing list": "CIPL_Rejected_CDP_01/PL_GEC-2026-0311.pdf",
  "Commercial invoice": "CIPL_Rejected_CDP_01/Invoice_GEC-2026-0311.pdf",
};

/** Every test fails when the browser console shows an error that the test did not name in `expected`. */
export const test = base.extend<{ expected: RegExp[] }>({
  expected: [[], { option: true }],
  page: async ({ page, expected }, use) => {
    const errors: string[] = [];
    page.on("console", (message) => {
      if (message.type() === "error") errors.push(message.text());
    });
    page.on("pageerror", (error) => errors.push(String(error)));
    await use(page);
    expect(errors.filter((text) => !expected.some((one) => one.test(text)))).toEqual([]);
  },
});
export { expect };

export async function signIn(page: Page) {
  await page.goto("/");
  await expect(page).toHaveURL(/sign-in/);
  await page.getByLabel("E-mail").fill("demo@example.test");
  await page.getByLabel("Password").fill(process.env.DEMO_PASSWORD ?? "");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Declarations", exact: true })).toBeVisible();
}

/** Upload one set and open the review once the documents are read. */
export async function openReview(page: Page, files: Record<string, string>) {
  await page.getByRole("link", { name: "Upload", exact: true }).click();
  for (const [label, file] of Object.entries(files)) {
    await page.getByLabel(label).setInputFiles(path.join(SETS, file));
  }
  await look(page, "upload");
  await page.getByRole("button", { name: "Upload and read" }).click();
  await page.getByRole("link", { name: "Check and approve" }).click();
  await expect(page.getByRole("heading", { name: "Check the documents" })).toBeVisible();
}

export async function edit(page: Page, label: string, value: string) {
  await page.getByLabel(label, { exact: true }).fill(value);
  await page.getByRole("button", { name: `Save (${label})` }).click();
}

/** The layout holds on a phone and on a desktop. With SCREENSHOTS=1 it is also saved in docs/evidence. */
export async function look(page: Page, name: string) {
  for (const [width, height] of [
    [390, 844],
    [1440, 900],
  ]) {
    await page.setViewportSize({ width, height });
    await page.evaluate(() => document.fonts.ready);
    // as a browser does itself when a field gets the focus on a screen of this size
    await page.evaluate(() => {
      if (document.activeElement !== document.body)
        document.activeElement?.scrollIntoView({ block: "nearest" });
    });
    const wide = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(wide, `${name} is wider than ${width} px`).toBeLessThanOrEqual(width);
    if (name.startsWith("review") && width > 1000) {
      // the paper and the fields scroll, the page itself does not
      expect(await page.evaluate(() => document.documentElement.scrollHeight)).toBe(height);
    }
    if (process.env.SCREENSHOTS) {
      await page.waitForTimeout(400); // the marked page scrolls into place after it is loaded
      await page.screenshot({
        path: path.join(REPO, `docs/evidence/${name}-${width}.jpg`),
        quality: 80,
      });
    }
  }
}
