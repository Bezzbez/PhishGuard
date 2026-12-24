import { type Page, expect, test } from "@playwright/test";
import { goTo, signIn } from "./helpers";

const email = (subject: string) => ({
  name: "note.eml",
  mimeType: "message/rfc822",
  buffer: Buffer.from(`From: Ann <ann@example.com>\r\nSubject: ${subject}\r\n\r\nHello.\r\n`),
});

/** Goes to the cases and starts typing there. */
async function leave(page: Page) {
  await goTo(page, "Cases");
  await page.getByLabel("Title", { exact: true }).fill("Typed while waiting");
}

test("a finished analysis does not pull anyone off another page", async ({ page }) => {
  await signIn(page, "analyst");
  const subject = `Slow ${crypto.randomUUID()}`;
  let hold = true;
  let asked = 0;
  await page.route("**/api/v1/jobs/*", async (route) => {
    asked += 1;
    if (!hold) return route.continue();
    const response = await route.fetch();
    const job = (await response.json()) as object;
    return route.fulfill({ response, json: { ...job, status: "running", analysis_id: null } });
  });
  await page.locator('input[type="file"]').setInputFiles(email(subject));
  await expect.poll(() => asked).toBeGreaterThan(1);
  await leave(page);
  hold = false;
  // Long enough for several questions to the server, if the page still asked.
  await page.waitForTimeout(700);
  const before = asked;
  await page.waitForTimeout(1500);
  expect(asked).toBe(before);
  await expect(page).toHaveURL(/\/cases$/);
  await expect(page.getByLabel("Title", { exact: true })).toHaveValue("Typed while waiting");

  await goTo(page, "Examine an email");
  await expect(page.getByText("Drop .eml or .msg files here")).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await page.goto(`/history?q=${encodeURIComponent(subject)}`);
  await expect(async () => {
    await page.reload();
    await expect(page.getByRole("link", { name: subject })).toBeVisible({ timeout: 2000 });
  }).toPass({ timeout: 30_000 });
});

test("a batch that was accepted does not pull anyone off another page", async ({ page }) => {
  await signIn(page, "analyst");
  let release = () => {};
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route("**/api/v1/analyses/batch", async (route) => {
    await held;
    await route.continue();
  });
  const announced = page.waitForRequest("**/api/v1/analyses/batch");
  const id = crypto.randomUUID();
  await page.locator('input[type="file"]').setInputFiles([email(`One ${id}`), email(`Two ${id}`)]);
  await announced;
  await leave(page);
  const answered = page.waitForResponse("**/api/v1/analyses/batch");
  release();
  await answered;
  await page.waitForTimeout(500);
  await expect(page).toHaveURL(/\/cases$/);
  await expect(page.getByLabel("Title", { exact: true })).toHaveValue("Typed while waiting");
});
