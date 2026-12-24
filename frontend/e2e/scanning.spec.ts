import { type Page, expect, test } from "@playwright/test";
import { expectAccessible, expectNoSideScroll, set3d, signIn } from "./helpers";

/**
 * Keeps the examination going until the returned function is called. It holds the upload, because an
 * email that this person examined before, in another test, has its result at once.
 */
async function hold(page: Page) {
  let release = () => {};
  const released = new Promise<void>((resolve) => (release = resolve));
  await page.route(/\/api\/v1\/analyses(\?|$)/, async (route) => {
    if (route.request().method() === "POST") await released;
    await route.continue();
  });
  return release;
}
const begin = (page: Page) => page.getByRole("button", { name: /A fake PayPal alert/ }).click();
const result = (page: Page) => page.getByRole("heading", { level: 1, name: /^Risk: / });

test("the scene moves only while an email is examined, and the result opens at once", async ({ page }) => {
  await set3d(page, true);
  await signIn(page, "analyst");
  const release = await hold(page);
  await expect(page.getByTestId("scanning")).toHaveCount(0);
  await begin(page);
  const scene = page.getByTestId("scanning");
  await expect(scene).toHaveAttribute("data-moving", "true");
  // On a phone the example is far below the sheet.
  await expect(page.getByText("Reading the email…")).toBeInViewport();
  // It must not look as if the app knew how far it is.
  await expect(page.getByRole("progressbar")).toHaveCount(0);
  await expectNoSideScroll(page);
  release();
  await expect(result(page)).toBeVisible({ timeout: 60_000 });
  await expect(scene).toHaveCount(0);
});

test("without 3D or with less motion, the still picture stays", async ({ page }) => {
  await set3d(page, false);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await signIn(page, "analyst");
  const release = await hold(page);
  await begin(page);
  const scene = page.getByTestId("scanning");
  await expect(scene.locator("img")).toBeVisible();
  await expect(scene.locator("canvas")).toHaveCount(0);
  await expectAccessible(page);
  release();
  await expect(result(page)).toBeVisible({ timeout: 60_000 });
  expect(errors).toEqual([]);
});

test("people who prefer no motion do not even load the 3D file", async ({ page }) => {
  await set3d(page, true);
  await page.emulateMedia({ reducedMotion: "reduce" });
  const files: string[] = [];
  page.on("request", (r) => files.push(r.url()));
  await signIn(page, "analyst");
  const release = await hold(page);
  await begin(page);
  await expect(page.getByTestId("scanning").locator("img")).toBeVisible();
  release();
  await expect(result(page)).toBeVisible({ timeout: 60_000 });
  expect(files.filter((f) => f.includes("scan3d"))).toEqual([]);
});
