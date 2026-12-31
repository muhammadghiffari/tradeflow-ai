import type { Page } from "@playwright/test";
import { HAPPY, REJECTED, edit, expect, look, openReview, signIn, test } from "./helpers";

const focused = (page: Page) =>
  page.evaluate(() => {
    const element = document.activeElement as HTMLElement | null;
    const label = element && "labels" in element && (element as HTMLInputElement).labels?.[0];
    return (label ? label.textContent : element?.innerText || element?.ariaLabel)?.trim() ?? "";
  });

/** Press Tab until this is focused, and see that the focus is always visible. */
async function tabTo(page: Page, name: string | RegExp) {
  for (let presses = 0; presses < 120; presses++) {
    const now = await focused(page);
    if (typeof name === "string" ? now === name : name.test(now)) return;
    await page.keyboard.press("Tab");
    const outline = await page.evaluate(() => {
      const element = document.activeElement;
      return element && element !== document.body
        ? getComputedStyle(element).outlineStyle
        : "solid";
    });
    expect(outline, `focus on "${await focused(page)}"`).not.toBe("none");
  }
  throw new Error(`Tab never reached ${name}`);
}

test("from sign-in to approval with the keyboard only", async ({ page }) => {
  await page.goto("/sign-in");
  await tabTo(page, "E-mail");
  await page.keyboard.type("demo@example.test");
  await tabTo(page, "Password");
  await page.keyboard.type(process.env.DEMO_PASSWORD ?? "");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Declarations", exact: true })).toBeVisible();
  // only the file dialog of Windows is replaced here; it belongs to the system and has its own keys
  await openReview(page, REJECTED);

  await tabTo(page, "Conflict: Packages");
  await page.keyboard.press("Enter");
  await type(page, "Packages, bill of lading", "480 CTNS");
  // after each correction the focus goes to the next open point
  await type(page, "CIF value, commercial invoice", "14618.00");
  await type(page, "Importer NIB, commercial invoice", "8120012345670");
  await type(page, "HS codes, commercial invoice", "73199000");
  await expect.poll(() => focused(page)).toMatch(/^Approve and send version/);
  await page.keyboard.press("Enter");
  await expect(page.getByText("The simulator accepted the declaration.")).toBeVisible();
});

async function type(page: Page, field: string, value: string) {
  await expect.poll(() => focused(page)).toBe(field);
  await page.keyboard.press("Control+A");
  await page.keyboard.type(value);
  await page.keyboard.press("Enter");
}

test.describe("what the API refuses", () => {
  test.use({ expected: [/status of 4(22|09)/] }); // the browser itself writes these in the console

  test("an unclear number and an old version are refused with a way out", async ({
    page,
    context,
  }) => {
    await signIn(page);
    await openReview(page, HAPPY);
    await edit(page, "Gross weight (kg), bill of lading", "4.500");
    await expect(
      page.getByRole("alert").filter({ hasText: "can be read in two ways" }),
    ).toBeVisible();
    await expect(page.getByRole("button", { name: /^Approve and send/ })).toBeDisabled();
    await expect(page.getByLabel("Gross weight (kg), bill of lading")).toBeFocused();
    await look(page, "review-refused-value");
    await page.getByRole("button", { name: /^Undo/ }).click();
    await expect(page.getByLabel("Gross weight (kg), bill of lading")).toBeFocused();

    const other = await context.newPage();
    await other.goto(page.url());
    await edit(other, "Vessel name, bill of lading", "MV CONTOH");
    await expect(other.getByRole("button", { name: "Approve and send version 2" })).toBeEnabled();

    await page.getByRole("button", { name: "Approve and send version 1" }).click();
    await page.getByRole("button", { name: "Load the newest version" }).click();
    await expect(page.getByLabel("Vessel name, bill of lading")).toHaveValue("MV CONTOH");
  });

  test("a renamed file is refused, and an admin adds a user", async ({ page }) => {
    await signIn(page);
    await page.getByRole("link", { name: "Upload", exact: true }).click();
    for (const label of Object.keys(HAPPY)) {
      await page.getByLabel(label).setInputFiles({
        name: "scan.pdf",
        mimeType: "application/pdf",
        buffer: Buffer.from("MZ not a PDF"),
      });
    }
    await page.getByRole("button", { name: "Upload and read" }).click();
    await expect(
      page.getByRole("alert").filter({ hasText: "not a PDF, PNG or JPG" }),
    ).toBeVisible();

    await page.getByRole("link", { name: "Add user" }).click();
    await page.getByLabel("E-mail").fill(`${crypto.randomUUID()}@example.test`);
    await page.getByLabel("Password").fill(crypto.randomUUID());
    await page.getByRole("button", { name: "Add user" }).click();
    await expect(page.getByText("can sign in now, as operator.")).toBeVisible();
    await look(page, "add-user");
  });
});

test("an unknown document leaves every field to a person", async ({ page }) => {
  await signIn(page);
  await page.getByRole("link", { name: "Upload", exact: true }).click();
  // a picture of one pixel for each type; the demo mode knows only its own files
  const pixel = (shade: number) =>
    page.evaluate((grey) => {
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = 200;
      const pen = canvas.getContext("2d");
      if (pen) {
        pen.fillStyle = `rgb(${grey},${grey},${grey})`;
        pen.fillRect(0, 0, 200, 200);
      }
      return canvas.toDataURL("image/png").split(",")[1];
    }, shade);
  for (const [index, label] of Object.keys(HAPPY).entries()) {
    const buffer = Buffer.from(await pixel(200 + index), "base64");
    await page
      .getByLabel(label)
      .setInputFiles({ name: `${index}.png`, mimeType: "image/png", buffer });
  }
  await page.getByRole("button", { name: "Upload and read" }).click();
  await page.getByRole("link", { name: "Check and approve" }).click();
  await expect(page.getByText(/\d+ points still block approval/)).toBeVisible();
  await expect(
    page.getByText("The demo mode knows only its own sample documents").first(),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: /^Approve and send/ })).toBeDisabled();
  await page
    .getByRole("button", { name: /^Record exception/ })
    .first()
    .click();
  await expect(page.getByText(/Operator exception\./).first()).toBeVisible();
  await page
    .getByRole("button", { name: /^The document has none/ })
    .first()
    .click();
  await look(page, "review-nothing-read");
});

test("a result that is not known is explained", async ({ page }) => {
  await signIn(page);
  await openReview(page, HAPPY);
  await page.getByRole("button", { name: /^Approve and send/ }).click();
  await expect(page.getByText("The simulator accepted the declaration.")).toBeVisible();
  // The simulator cannot be made to stay silent five times, so only the status in the two answers is changed here.
  await page.route(/\/api\/batches\/[0-9a-f-]+$/, async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), status: "uncertain" } });
  });
  await page.route(/\/submission$/, async (route) => {
    const response = await route.fetch();
    await route.fulfill({
      response,
      json: {
        ...(await response.json()),
        status: "uncertain",
        reference: null,
        reason: "Customs could not be reached.",
      },
    });
  });
  await page.reload();
  await expect(page.getByText(/may already have this declaration/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
  await expect(page.getByRole("link", { name: "See the data" })).toBeVisible();
  await look(page, "result-not-known");
});

test.describe("when the server is away for a moment", () => {
  test.use({ expected: [/status of 502/] });

  test("the page goes on by itself", async ({ page }) => {
    await signIn(page);
    let failed = 0;
    await page.route(/\/api\/batches\/[0-9a-f-]+$/, async (route) => {
      if (failed++ === 0) await route.fulfill({ status: 502, body: "" });
      else await route.continue();
    });
    await openReview(page, HAPPY);
    expect(failed).toBeGreaterThan(1);
  });
});
