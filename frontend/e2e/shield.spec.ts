import { type Page, expect, test } from "@playwright/test";
import { expectAccessible, expectNoSideScroll, set3d, signIn } from "./helpers";

async function openSample(page: Page) {
  await signIn(page, "analyst");
  await page.getByRole("button", { name: /QR code that hides a link/ }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Risk: /, { timeout: 60_000 });
}

test("a computer without 3D keeps the still shield", async ({ page }) => {
  await set3d(page, false);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  // The sign-in page has a 3D file of its own.
  const files: string[] = [];
  page.on("requestfinished", (r) => files.push(r.url()));
  await openSample(page);
  const shield = page.getByTestId("shield");
  await shield.scrollIntoViewIfNeeded();
  await expect.poll(() => files.some((f) => f.includes("shield3d"))).toBe(true);
  await expect(shield.locator("svg")).toBeVisible();
  await expect(shield.locator("canvas")).toHaveCount(0);
  await expect(page.getByText(/Each side of the shield is one check/)).toBeVisible();
  await expectAccessible(page);
  await expectNoSideScroll(page);
  expect(errors).toEqual([]);
});

test("the shield moves where 3D works, and stops for people who prefer no motion", async ({ page }) => {
  await set3d(page, true);
  // The still shield loads nothing extra.
  await page.emulateMedia({ reducedMotion: "reduce" });
  const files: string[] = [];
  page.on("request", (r) => files.push(r.url()));
  await openSample(page);
  const shield = page.getByTestId("shield");
  await shield.scrollIntoViewIfNeeded();
  await expect(shield.locator("svg")).toBeVisible();
  expect(files.filter((f) => f.includes("shield3d"))).toEqual([]);

  await page.emulateMedia({ reducedMotion: "no-preference" });
  await expect(shield.locator("canvas")).toHaveCount(1);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect(shield.locator("canvas")).toHaveCount(0);
  await expect(shield.locator("svg")).toBeVisible();
});
