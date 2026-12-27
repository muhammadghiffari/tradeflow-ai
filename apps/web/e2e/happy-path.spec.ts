import { HAPPY, expect, look, openReview, signIn, test } from "./helpers";

test("three documents go from upload to accepted, and the history has every step", async ({
  page,
}) => {
  await page.goto("/sign-in");
  await look(page, "sign-in");
  await signIn(page);
  await expect(page.getByText("Connected to a CEISA simulator, not to customs.")).toBeVisible();
  await expect(page.getByText("Demo mode")).toBeVisible();
  await openReview(page, HAPPY);

  const original = page.getByRole("link", { name: /^Open BL_/ });
  const pdf = await page.request.get((await original.getAttribute("href")) ?? "");
  expect(pdf.headers()["content-type"]).toBe("application/pdf");
  expect((await pdf.body()).subarray(0, 5).toString()).toBe("%PDF-");

  // going to a field marks its value on the page
  await page.getByLabel("Gross weight (kg), bill of lading").focus();
  await expect(page.getByAltText(/^Bill of lading, page 1/)).toBeVisible();
  await expect(page.locator(".mark").first()).toBeVisible();
  await look(page, "review-ready");

  await page.getByRole("button", { name: "Approve and send version 1" }).click();
  await expect(page.getByText("The simulator accepted the declaration.")).toBeVisible();
  await expect(page.getByText(/PIB-\d{18}-ACCEPTED/).first()).toBeVisible();
  await look(page, "accepted");

  await page.getByRole("link", { name: "History" }).click();
  for (const step of [
    "Accepted by the simulator",
    "Sent to the simulator",
    "Approved",
    "Documents read",
    "Documents uploaded",
  ]) {
    await expect(page.getByText(step, { exact: true }).first()).toBeVisible();
  }
  await look(page, "history");

  await page.getByRole("link", { name: "Declarations" }).click();
  await expect(page.getByRole("cell", { name: "Accepted" }).first()).toBeVisible();
  await look(page, "declarations");
});
