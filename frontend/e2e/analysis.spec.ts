import { type Page, expect, test } from "@playwright/test";
import { expectAccessible, expectNoSideScroll, signIn } from "./helpers";

const sample = (path: string) => `../samples/${path}.eml`;

async function open(page: Page, path: string) {
  await page.goto("/");
  await page.locator('input[type="file"]').setInputFiles(sample(path));
}

test.beforeEach(async ({ page }) => signIn(page, "analyst"));

test("a phishing email gets a verdict tied to its evidence", async ({ page }) => {
  const problems: string[] = [];
  page.on("console", (m) => m.type() === "error" && problems.push(m.text()));
  page.on("pageerror", (e) => problems.push(e.message));
  await open(page, "phishing/credential-paypal");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Risk: Critical");
  const mark = page.getByRole("button", { name: /your account within|verify your account/ });
  await mark.first().click();
  await expect(page.getByText("Pressure to confirm an account").last()).toBeVisible();
  await expectAccessible(page);
  await expectNoSideScroll(page);
  expect(problems).toEqual([]);
});

test("a fake complaint shows its story, its pressure and the disguised address", async ({ page }) => {
  await open(page, "phishing/complaint-listing");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/Risk: (High|Critical)/);
  await expect(page.getByText("Threatens action because of a complaint").first()).toBeVisible();
  await expect(page.getByText("Link to a bare IP address").first()).toBeVisible();
  await expect(page.locator('a[href*="030052000416"]')).toHaveCount(0);
});

test("a line connects the open finding to its evidence", async ({ page, isMobile }) => {
  await open(page, "phishing/credential-paypal");
  await expect(page.locator('.stain[data-active="true"]').first()).toBeVisible();
  // Phones stack the columns, so the matching number and highlight carry the link there.
  await expect(page.getByTestId("leader").locator("path")).toHaveCount(isMobile ? 0 : 1);
});

test("nothing from the email becomes a link or a live address", async ({ page }) => {
  await open(page, "phishing/credential-paypal");
  await expect(page.getByText("hxxp://paypa1[.]test/login").first()).toBeVisible();
  // Links to other pages of PhishGuard are fine. Nothing may lead out of it.
  await expect(page.locator("main a[href]:not([href^='/'])")).toHaveCount(0);
  await expect(page.locator("main a[href^='//']")).toHaveCount(0);
  // The only form is the one for the analyst's own verdict, below the evidence.
  await expect(page.locator("main form:not(#decision form), main iframe, main img")).toHaveCount(0);
  expect(await page.locator("body").innerText()).not.toMatch(/https?:\/\//);
});

test("a legitimate email is low and says what was not checked", async ({ page }) => {
  await open(page, "legitimate/newsletter");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Risk: Low");
  await expect(page.getByText("What was checked, and what was not")).toBeVisible();
  await expectAccessible(page);
});

test("unusable input gives a clear message", async ({ page }) => {
  await open(page, "malformed/not-an-email");
  await expect(page.getByRole("alert")).toContainText("No email headers were found");
  await expectAccessible(page);
});

test("an oversized file gives a clear message", async ({ page }) => {
  await page.goto("/");
  await page.locator('input[type="file"]').setInputFiles({
    name: "big.eml",
    mimeType: "message/rfc822",
    buffer: Buffer.alloc(26 * 1024 * 1024 + 1, "a"),
  });
  await expect(page.getByRole("alert")).toContainText("25 MB");
});

test("pasted text works with the keyboard alone", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Plain text" }).focus();
  await page.keyboard.press("Enter");
  await page.getByRole("textbox").fill("See you on Thursday.");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Risk: Not enough evidence");
  await expectNoSideScroll(page);
});
