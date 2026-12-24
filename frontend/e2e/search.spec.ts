import { type Page, expect, test } from "@playwright/test";
import { examineMany, expectAccessible, expectNoSideScroll, signIn } from "./helpers";

const dialog = (page: Page) => page.getByRole("dialog", { name: "Search" });
const field = (page: Page) => page.getByRole("combobox", { name: "Search emails, cases and pages" });

test("Ctrl K finds an email with the keyboard alone", async ({ page }) => {
  await signIn(page, "analyst");
  const id = await examineMany(page, 6);
  await page.keyboard.press("Control+k");
  await expect(field(page)).toBeFocused();
  await expect(page.getByRole("option", { name: "Dashboard" })).toBeVisible();
  await expectAccessible(page);
  await page.keyboard.type(id);
  const emails = page.getByRole("group", { name: "Emails" }).getByRole("option");
  await expect(emails).toHaveCount(6);
  await expect(emails.last()).toHaveText("All 6 in History");
  await expect(emails.first()).toHaveAttribute("aria-selected", "true");
  await expectAccessible(page);
  await expectNoSideScroll(page);
  await page.keyboard.press("ArrowDown");
  await expect(emails.nth(1)).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/analyses\//);
  await expect(dialog(page)).toHaveCount(0);

  await page.getByRole("button", { name: "Search", exact: true }).click();
  await field(page).fill(id);
  await emails.last().click();
  await expect(page).toHaveURL(new RegExp(`/history\\?q=${id}$`));
  await expect(page.getByText("6 analyses")).toBeVisible();
});

test("nothing found says so, and Escape closes", async ({ page }) => {
  await signIn(page, "analyst");
  await page.keyboard.press("Control+k");
  await field(page).fill(crypto.randomUUID());
  await expect(dialog(page)).toContainText("Nothing matches");
  await expect(dialog(page)).toContainText("The text of emails is not searched.");
  await expectAccessible(page);
  await page.keyboard.press("Escape");
  await expect(dialog(page)).toHaveCount(0);
});

test("an answer that comes late does not replace a newer one", async ({ page }) => {
  await signIn(page, "analyst");
  await page.route("**/api/v1/cases?q=slow*", async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 1500));
    await route.continue().catch(() => undefined);
  });
  await page.keyboard.press("Control+k");
  await field(page).fill("slow");
  await page.waitForTimeout(400);
  await field(page).fill("dash");
  await expect(page.getByRole("option", { name: "Dashboard" })).toBeVisible();
  await page.waitForTimeout(1600);
  await expect(page.getByRole("option", { name: "Dashboard" })).toHaveAttribute("aria-selected", "true");
  await expect(dialog(page).getByRole("alert")).toHaveCount(0);
});

test("a viewer finds only what is shared", async ({ browser }) => {
  const [mine, theirs] = await Promise.all([browser.newPage(), browser.newPage()]);
  await signIn(mine, "analyst");
  const id = await examineMany(mine, 1);
  await signIn(theirs, "viewer");
  await theirs.keyboard.press("Control+k");
  // The pages of the menu of a viewer: Cases, Analyses, Rules and Detection quality.
  await expect(theirs.getByRole("option")).toHaveCount(4);
  await field(theirs).fill(id);
  await expect(dialog(theirs)).toContainText("Nothing matches");
  await Promise.all([mine.close(), theirs.close()]);
});
