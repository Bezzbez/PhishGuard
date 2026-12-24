import { expect, test } from "@playwright/test";
import { PASSWORD, expectAccessible, expectNoSideScroll, set3d } from "./helpers";

test("people can sign in without waiting for the 3D shield", async ({ page }, info) => {
  await set3d(page, true);
  const files: string[] = [];
  page.on("request", (r) => files.push(r.url()));
  // The file never arrives.
  await page.route(/glass3d/, () => {});
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Sign in to examine.");
  const phone = info.project.name === "phone";
  if (phone) await expect(page.getByTestId("glass")).toBeHidden();
  else await expect(page.getByTestId("glass").locator("svg")).toBeVisible();
  await expectAccessible(page);
  await expectNoSideScroll(page);
  await page.getByLabel("Email address").fill("viewer@example.com");
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Cases" })).toBeVisible();
  // A phone has no room for the shield, so it does not load it.
  if (phone) expect(files.filter((f) => f.includes("glass3d"))).toEqual([]);
});

test("the glass shield moves where 3D works, and stops for people who prefer no motion", async ({ page }, info) => {
  test.skip(info.project.name === "phone", "The shield is not on the phone");
  await set3d(page, true);
  await page.emulateMedia({ reducedMotion: "reduce" });
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  // A mistake in a shader is only written to the console.
  page.on("console", (m) => m.type() === "error" && m.text().includes("THREE") && errors.push(m.text()));
  await page.goto("/");
  const glass = page.getByTestId("glass");
  await expect(glass.locator("svg")).toBeVisible();
  await expect(glass.locator("canvas")).toHaveCount(0);
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await expect(glass).toHaveAttribute("data-moving", "true");
  expect(errors).toEqual([]);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect(glass.locator("canvas")).toHaveCount(0);
  await expect(glass.locator("svg")).toBeVisible();
});

test("a computer without 3D keeps the still shield", async ({ page }, info) => {
  test.skip(info.project.name === "phone", "The shield is not on the phone");
  await set3d(page, false);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const asked = page.waitForResponse(/glass3d/);
  await page.goto("/");
  await asked;
  const glass = page.getByTestId("glass");
  await expect(glass.locator("canvas")).toHaveCount(0);
  await expect(glass.locator("svg")).toBeVisible();
  expect(errors).toEqual([]);
});
