import { expect, test } from "@playwright/test";
import { expectAccessible, expectNoSideScroll, goTo, signIn } from "./helpers";

test("blocking a person is confirmed by name and can be undone", async ({ page }, info) => {
  const name = `Block ${info.project.name} ${info.retry} ${Date.now()}`;
  const email = `${name.toLowerCase().replaceAll(" ", "-")}@example.com`;
  await signIn(page, "administrator");
  await goTo(page, "Users");
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByLabel("Email address").fill(email);
  await page.getByRole("button", { name: "Add and get a password link" }).click();
  await expect(page.getByRole("heading", { name: `Give ${name} this link` })).toBeInViewport();
  await page.getByRole("button", { name: "Done", exact: true }).click();
  await expect(page.getByText(/\/set-password#/)).toHaveCount(0);

  const row = page.getByRole("listitem").filter({ hasText: email });
  await expect(row.getByText("Has not chosen a password yet")).toBeVisible();
  const deactivate = row.getByRole("button", { name: `Deactivate ${name}` });
  await deactivate.click();
  await expect(row.getByRole("button", { name: "Cancel" })).toBeFocused();
  await expectAccessible(page);
  await expectNoSideScroll(page);
  await page.keyboard.press("Enter");
  await expect(deactivate).toBeFocused();
  await deactivate.click();
  await row.getByRole("button", { name: `Sign out and block ${name}` }).click();
  await expect(row.getByText("Deactivated")).toBeVisible();
  await expect(row.getByRole("combobox")).toBeDisabled();
  await row.getByRole("button", { name: `Reactivate ${name}` }).click();
  await expect(row.getByText("Deactivated")).toHaveCount(0);
});

test("the audit log is grouped by day, and a filter says what it covers", async ({ page }) => {
  await signIn(page, "administrator");
  await goTo(page, "Audit log");
  await expect(page.getByRole("heading", { level: 2, name: /^Today, / })).toBeVisible();
  await page.getByRole("button", { name: "Signing in" }).click();
  await expect(page).toHaveURL(/kind=signing-in/);
  await expect(page.getByText(/^[\d,]+ of (the newest|all) [\d,]+ entries/)).toBeVisible();
  await expect(page.locator("main li").first()).toBeVisible();
  await expect(page.locator("main li").filter({ hasText: /Examined|Added a user|case/ })).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole("button", { name: "Signing in" })).toHaveAttribute("aria-pressed", "true");
  await expectAccessible(page);
  await expectNoSideScroll(page);
});

test("each setting says how it stands now, and that a change is not saved yet", async ({ page }) => {
  await signIn(page, "administrator");
  await goTo(page, "Settings");
  const keep = page.getByRole("region", { name: "Keep uploaded emails" });
  await expect(page.getByText("Now:")).toHaveCount(3);
  await expect(keep.getByText("Not saved yet")).toHaveCount(0);
  await keep.getByLabel("Days to keep an email").fill("45");
  await expect(keep.getByText("Not saved yet")).toBeVisible();
  await expectAccessible(page);
  await expectNoSideScroll(page);
});
