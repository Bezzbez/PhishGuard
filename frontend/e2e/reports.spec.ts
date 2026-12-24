import { readFile } from "node:fs/promises";
import { type Download, type Page, expect, test } from "@playwright/test";
import { expectAccessible, expectNoSideScroll, signIn } from "./helpers";

async function caseWithHostileEmail(page: Page, title: string) {
  await page.goto("/");
  await page.locator('input[type="file"]').setInputFiles({
    name: "note.eml",
    mimeType: "message/rfc822",
    buffer: Buffer.from(
      `From: "PayPal" <a@paypa1.test>\r\nTo: sam@example.org\r\nSubject: ${title}\r\n` +
        "Content-Type: text/html\r\n\r\nDear customer, verify your password within 24 hours: " +
        '<a href="http://paypa1.test/login">https://www.paypal.com</a>\r\n',
    ),
  });
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Risk: /);
  await page.getByRole("button", { name: "Start a new case with this email" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(title);
  await page.getByLabel("Add a note").fill('<img src="http://evil.test/x"> <b>clicked</b>');
  await page.getByRole("button", { name: "Add the note" }).click();
  await expect(page.getByRole("region", { name: "Notes" })).toContainText("<b>clicked</b>");
}

const dialogOf = (page: Page) => page.getByRole("dialog", { name: /^Report/ });

async function openReport(page: Page) {
  if (!(await dialogOf(page).isVisible())) await page.getByRole("button", { name: "Report", exact: true }).click();
  await expect(dialogOf(page).getByRole("link", { name: "Download as PDF" })).toBeVisible();
}

async function download(page: Page, label: string): Promise<Download> {
  const started = page.waitForEvent("download");
  await openReport(page);
  await dialogOf(page).getByRole("link", { name: label }).click();
  return started;
}

test("the report downloads in three formats, and the HTML one is inert", async ({
  page,
  browser,
}, info) => {
  await signIn(page, "analyst");
  const title = `<script>alert(1)</script> ${crypto.randomUUID()}`;
  await caseWithHostileEmail(page, title);
  await expectAccessible(page);
  await expectNoSideScroll(page);

  // The preview says what the report holds, and names the title as text.
  await openReport(page);
  const preview = dialogOf(page);
  await expect(preview).toContainText(title);
  await expect(preview).toContainText("1 email");
  await expect(preview).toContainText("1 note");
  await expect(preview).toContainText(/\d+ findings?: /);
  await expect(preview).toContainText("so share it with care");
  await expectAccessible(page);
  await expectNoSideScroll(page);
  await page.keyboard.press("Escape");
  await expect(preview).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Report", exact: true })).toBeFocused();

  const start: Record<string, string> = { PDF: "%PDF-", HTML: "<!DOCTYPE html>", JSON: "{" };
  for (const [label, first] of Object.entries(start)) {
    const file = await download(page, `Download as ${label}`);
    expect(file.suggestedFilename()).toMatch(
      new RegExp(`^phishguard-case-\\d+\\.${label.toLowerCase()}$`),
    );
    expect((await readFile(await file.path())).toString("latin1").startsWith(first)).toBe(true);
  }

  const saved = info.outputPath("report.html");
  await (await download(page, "Download as HTML")).saveAs(saved);
  // Opened the way a colleague would, from the disk.
  const reader = await (await browser.newContext()).newPage();
  const requests: string[] = [];
  const problems: string[] = [];
  reader.on("request", (request) => requests.push(request.url()));
  reader.on("console", (message) => problems.push(message.text()));
  reader.on("dialog", (dialog) => {
    problems.push(dialog.message());
    void dialog.dismiss();
  });
  await reader.goto(`file:///${saved.replaceAll("\\", "/")}`);
  await expect(reader.getByRole("heading", { level: 1 })).toHaveText(title);
  await expect(reader.getByText("<b>clicked</b>")).toBeVisible();
  await expect(reader.getByText("hxxp://paypa1[.]test/login").first()).toBeVisible();
  expect(requests).toHaveLength(1);
  expect(problems).toEqual([]);
  await expect(reader.locator("a, img, script, iframe, form")).toHaveCount(0);
  await expectAccessible(reader);
  await expectNoSideScroll(reader);
  await reader.context().close();
});

test("a viewer can download the report of a shared case", async ({ page, browser }) => {
  await signIn(page, "analyst");
  await caseWithHostileEmail(page, `Shared ${crypto.randomUUID()}`);
  await page.getByLabel("Viewer to share with").selectOption({ label: "Test viewer" });
  await page.getByRole("button", { name: "Share", exact: true }).click();
  await expect(page.getByRole("button", { name: "Stop sharing with Test viewer" })).toBeVisible();

  const viewer = await (await browser.newContext()).newPage();
  await signIn(viewer, "viewer");
  await viewer.goto(page.url());
  const file = await download(viewer, "Download as JSON");
  const report: unknown = JSON.parse(await readFile(await file.path(), "utf8"));
  expect(report).toMatchObject({ schema: "phishguard.case-report/1", created_by: "Test viewer" });
  await expectAccessible(viewer);
  await expectNoSideScroll(viewer);
  await viewer.context().close();
});

test("the report of an email is the one of its case", async ({ page }) => {
  await signIn(page, "analyst");
  await page.goto("/");
  await page.locator('input[type="file"]').setInputFiles({
    name: "lunch.eml",
    mimeType: "message/rfc822",
    buffer: Buffer.from(`From: a@example.com\r\nTo: sam@example.org\r\nSubject: Lunch ${crypto.randomUUID()}\r\n\r\nSee you.`),
  });
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Risk: /);
  const result = page.url();
  await page.getByRole("button", { name: "Report", exact: true }).click();
  await expect(dialogOf(page)).toContainText("This email is in no case yet.");
  await expectAccessible(page);
  await dialogOf(page).getByRole("link", { name: /start one with this email/ }).click();
  await expect(dialogOf(page)).toHaveCount(0);
  await page.getByRole("button", { name: "Start a new case with this email" }).click();
  await expect(page).toHaveURL(/\/cases\//);
  await page.goto(result);
  await openReport(page);
  await expect(dialogOf(page)).toContainText("A report covers a whole case, not only this email.");
  await expectNoSideScroll(page);
});
