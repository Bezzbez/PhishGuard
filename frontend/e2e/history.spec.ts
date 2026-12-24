import { type Page, expect, test } from "@playwright/test";
import { expectAccessible, expectNoSideScroll, goTo, signIn, signOut } from "./helpers";

/** Tests run at the same time on one database, so each one uses its own subject. */
async function examine(page: Page, subject: string, body = "See you on Thursday.") {
  await page.goto("/");
  await page.locator('input[type="file"]').setInputFiles({
    name: "note.eml",
    mimeType: "message/rfc822",
    buffer: Buffer.from(
      `From: Ann <ann@example.com>\r\nTo: sam@example.org\r\nSubject: ${subject}\r\n\r\n${body}\r\n`,
    ),
  });
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Risk: /);
}
const unique = () => `Note ${crypto.randomUUID()}`;
const list = (page: Page) => page.getByRole("list", { name: "Analyses" }).getByRole("listitem");

test.beforeEach(async ({ page }) => signIn(page, "analyst"));

test("a result survives a reload and can be found and deleted", async ({ page }) => {
  const subject = unique();
  await examine(page, subject);
  const address = page.url();
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Risk: /);

  await goTo(page, "History");
  await page.getByRole("searchbox").fill(subject);
  await page.keyboard.press("Enter");
  await expect(list(page)).toHaveCount(1);
  await expectAccessible(page);
  await expectNoSideScroll(page);
  await page.getByRole("link", { name: subject }).click();
  await page.getByRole("link", { name: "Open the result" }).click();

  await page.getByRole("button", { name: "Delete" }).click();
  await expect(page.getByRole("button", { name: "Keep it" })).toBeFocused();
  await page.getByRole("button", { name: "Delete it" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("History");
  await page.goto(address);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("This analysis cannot be shown.");
});

test("filters narrow the list and stay in the address", async ({ page }) => {
  const subject = unique();
  await examine(page, subject);
  await page.goto(`/history?q=${encodeURIComponent(subject)}`);
  await expect(list(page)).toHaveCount(1);
  await page.getByRole("button", { name: "Critical" }).click();
  await expect(page.getByText("No analysis matches these filters.")).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: "Critical" })).toHaveAttribute("aria-pressed", "true");
  await page.goBack();
  await expect(list(page)).toHaveCount(1);
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Export this list as CSV" }).click();
  expect((await download).suggestedFilename()).toMatch(/\.csv$/);
});

test("an attached email can be examined while its parent is at hand", async ({ page }) => {
  const inner = unique();
  await page.goto("/");
  await page.locator('input[type="file"]').setInputFiles({
    name: "forwarded.eml",
    mimeType: "message/rfc822",
    buffer: Buffer.from(
      [
        "From: Ann <ann@example.com>", "To: sam@example.org", `Subject: Fwd ${inner}`, "MIME-Version: 1.0",
        'Content-Type: multipart/mixed; boundary="b"', "", "--b", "Content-Type: text/plain", "", "Is this real?",
        "--b", "Content-Type: message/rfc822", "", "From: Bob <bob@example.net>", `Subject: ${inner}`, "",
        "Hello.", "--b--", "",
      ].join("\r\n"),
    ),
  });
  const parent = page.getByText("Another email is attached to this one.");
  await expect(parent).toBeVisible();
  const address = page.url();
  await page.getByRole("button", { name: `Examine “${inner}”` }).click();
  await expect(parent).toBeHidden();
  await page.goto(address);
  await expect(page.getByText("To examine it, upload the attached email as its own file.")).toBeVisible();
});

test("a viewer does not see what others examined", async ({ page }) => {
  const subject = unique();
  await examine(page, subject);
  const address = page.url();
  await signOut(page);
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
  await signIn(page, "viewer");
  await page.goto(`/history?q=${encodeURIComponent(subject)}`);
  await expect(page.getByText("No analysis matches these filters.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Export this list as CSV" })).toHaveCount(0);
  await page.goto(address);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("This analysis cannot be shown.");
});
