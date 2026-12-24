import { expect, test } from "@playwright/test";
import { expectAccessible, expectNoSideScroll, goTo, signIn } from "./helpers";

test("an Outlook file is examined and says what is missing", async ({ page }) => {
  await signIn(page, "analyst");
  await page.locator('input[type="file"]').setInputFiles("../samples/phishing/outlook-invoice.msg");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Risk: (High|Critical)$/);
  await expect(page.getByText("invoice.pdf.exe").first()).toBeVisible();
  await expect(page.getByText(/rebuilt from an Outlook .msg file/)).toBeVisible();
});

test("the link inside a QR code is shown and marked", async ({ page }) => {
  await signIn(page, "analyst");
  await page.getByRole("button", { name: "A QR code that hides a link" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Risk: (High|Critical)$/);
  await expect(page.getByText("Found in: QR code")).toBeVisible();
  await expect(page.getByText("hxxp://paypa1[.]test/login").first()).toBeVisible();
  await expect(page.locator("main a[href]:not([href^='/']), main img")).toHaveCount(0);
  await expectAccessible(page);
});

test("an administrator controls the DKIM lookup @settings", async ({ page }) => {
  await signIn(page, "administrator");
  await goTo(page, "Settings");
  await expect(page.getByLabel("Look up DKIM keys")).not.toBeChecked();
  await expectAccessible(page);
  await expectNoSideScroll(page);
  await page.getByLabel("Look up DKIM keys").check();
  await page.locator("form", { hasText: "Look up DKIM keys" }).getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("alert")).toContainText("Enter the DNS server");
  await page.getByLabel("Look up DKIM keys").uncheck();
  await page.getByLabel("DNS server").fill("192.0.2.53");
  await page.locator("form", { hasText: "Look up DKIM keys" }).getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Saved. Lookups are off.")).toBeVisible();
});
