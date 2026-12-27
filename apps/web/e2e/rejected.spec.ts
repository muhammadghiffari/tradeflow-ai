import { REJECTED, edit, expect, look, openReview, signIn, test } from "./helpers";

test("a set with mistakes is blocked, corrected, rejected with a reason, and corrected again", async ({
  page,
}) => {
  await signIn(page);
  await openReview(page, REJECTED);

  const approve = page.getByRole("button", { name: /^Approve and send/ });
  await expect(approve).toBeDisabled();
  await expect(page.getByText("Packages: the papers do not agree")).toBeVisible();
  await expect(page.getByLabel("Packages, bill of lading", { exact: true })).toHaveValue(
    "500 CTNS",
  );
  await expect(page.getByLabel("Packages, packing list", { exact: true })).toHaveValue(
    "480 CARTONS",
  );
  const bar = page.getByRole("region", { name: "Approval" });
  await bar.getByRole("button", { name: "Conflict: Packages" }).click();
  await expect(page.getByLabel("Packages, bill of lading", { exact: true })).toBeFocused();
  await look(page, "review-blocked");

  await edit(page, "Packages, bill of lading", "480 CTNS");
  await expect(page.getByText("Packages: the papers do not agree")).toBeHidden();
  await edit(page, "CIF value, commercial invoice", "14618.00");
  await edit(page, "Importer NIB, commercial invoice", "8120012345670");
  await edit(page, "HS codes, commercial invoice", "73190000"); // 8 digits, and the simulator does not know it
  await approve.click();

  await expect(page.getByText("Reason given by the simulator")).toBeVisible();
  await expect(page.getByText(/tidak ditemukan dalam BTKI \(E_PIB_001\)/).first()).toBeVisible();
  await look(page, "rejected");

  await page.getByRole("link", { name: "Correct the data" }).click();
  await expect(page.getByRole("heading", { name: "Check the documents" })).toBeVisible();
  await expect(page.getByText(/E_PIB_001/)).toBeVisible();
  await edit(page, "HS codes, commercial invoice", "73199000");
  await approve.click();
  await expect(page.getByText("The simulator accepted the declaration.")).toBeVisible();
  await expect(page.getByText("Rejected by the simulator")).toBeVisible(); // still in the history
});
