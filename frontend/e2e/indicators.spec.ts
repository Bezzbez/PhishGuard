import { type Page, expect, test } from "@playwright/test";
import { expectAccessible, expectNoSideScroll, goTo, openMenu, signIn, signOut } from "./helpers";

/** Tests run at the same time on one database, so each one uses its own names. */
const unique = () => `x${crypto.randomUUID().slice(0, 13)}`;

async function examine(page: Page, subject: string, url: string, headers: string[] = []) {
  await page.goto("/");
  await page.locator('input[type="file"]').setInputFiles({
    name: "note.eml",
    mimeType: "message/rfc822",
    buffer: Buffer.from(
      [
        `From: Ann <${unique()}@example.net>`,
        "To: sam@example.org",
        `Subject: ${subject}`,
        "Date: Tue, 08 Dec 2026 09:15:00 +0000",
        `Message-ID: <${unique()}@example.net>`,
        ...headers,
        "",
        `See ${url}`,
        "",
      ].join("\r\n"),
    ),
  });
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Risk: /);
}

async function screenshot(page: Page, name: string) {
  await page.screenshot({ path: test.info().outputPath(`${name}.png`), fullPage: true });
}

test.beforeEach(async ({ page }) => signIn(page, "analyst"));

test("a link that was in an earlier email is recognized and can be classified", async ({ page }) => {
  const name = unique();
  await examine(page, `First ${name}`, `https://${name}.test/login#sam@example.org`);
  await expect(page.getByText("Nothing worth noting is shared with other emails")).toBeVisible();
  await page.getByRole("button", { name: "Start a new case with this email" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(`First ${name}`);

  await examine(page, `Second ${name}`, `https://${name}.test/login#sam@example.org`);
  const shared = page.getByRole("list", { name: "Shared with other emails" });
  const link = shared.getByRole("listitem").filter({ hasText: `hxxps://${name}[.]test/login#[recipient]` });
  await expect(link).toContainText("Unknown");
  await expect(link).toContainText("in 1 other email");
  await expect(link.getByRole("link", { name: /^Case \d+: First/ })).toBeVisible();
  // Nothing from an email can be clicked, and the recipient is not shown.
  for (const anchor of await shared.getByRole("link").all()) {
    expect(await anchor.getAttribute("href")).toMatch(/^\/(analyses|cases|indicators)/);
  }
  await expect(shared).not.toContainText("sam@");
  await expectAccessible(page);
  await expectNoSideScroll(page);
  await screenshot(page, "seen");
  const second = page.url();

  await link.getByRole("link", { name: /^Classify it/ }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Indicators");
  const emails = page.getByRole("list", { name: `Emails with hxxps://${name}` });
  await expect(emails.getByRole("listitem")).toHaveCount(2);
  await page.getByRole("radio", { name: /^Malicious/ }).check();
  await page.getByLabel("Why?").fill("<b>Fake login page</b>");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Malicious, according to Test analyst")).toBeVisible();
  await expect(page.getByLabel("Why?")).toHaveValue("");
  await expect(page.getByRole("status", { name: "Messages" })).toContainText("Classified as Malicious.");
  await expectAccessible(page);
  await expectNoSideScroll(page);
  await screenshot(page, "indicators");

  await page.goto(second);
  const first = shared.getByRole("listitem").first();
  await expect(first).toContainText("Malicious");
  await expect(first).toContainText("“<b>Fake login page</b>”");
  await first.getByRole("link", { name: `First ${name}`, exact: true }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Risk: /);
});

test("the list of indicators is filtered, sorted and exported", async ({ page }) => {
  const name = unique();
  await examine(page, name, `https://${name}.test/a`);
  await goTo(page, "Indicators");
  await page.getByRole("searchbox").fill(`${name}.test`);
  await page.keyboard.press("Enter");
  const list = page.getByRole("list", { name: "Indicators" }).locator("> li");
  await expect(list).toHaveCount(2);
  await page.getByRole("button", { name: "Domain or IP" }).click();
  await expect(list).toHaveCount(1);
  await page.reload();
  await expect(page.getByRole("button", { name: "Domain or IP" })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: `${name}[.]test` }).click();
  await expect(page.getByRole("link", { name, exact: true })).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Export this list as CSV" }).click();
  expect((await download).suggestedFilename()).toBe("phishguard-indicators.csv");
  // The state lives in the address, so it changes a moment after the click.
  await page.getByLabel("In more than one email").click();
  await expect(page.getByLabel("In more than one email")).toBeChecked();
  await expect(page.getByText("No indicator matches these filters.")).toBeVisible();
  await expectAccessible(page);
  await page.goBack();
  await expect(list).toHaveCount(1);
  await page.goForward();
  await page.getByRole("button", { name: "Show everything" }).click();
  await expect(list.first()).toBeVisible();
  await expectNoSideScroll(page);
});

test("the keyboard moves between indicators, opens one and closes it", async ({ page }) => {
  const name = unique();
  await examine(page, name, `https://${name}.test/a`);
  await page.goto(`/indicators?q=${name}`);
  const rows = page.locator("button[data-row]");
  await expect(rows).toHaveCount(2);
  await expect(page.getByText("Not judged yet")).toHaveCount(2);
  await rows.first().focus();
  await page.keyboard.press("ArrowDown");
  await expect(rows.nth(1)).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await expect(rows.nth(1)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("link", { name, exact: true })).toBeVisible();
  await expect(page).toHaveURL(/open=/);
  await expect(rows.nth(1)).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(rows.nth(1)).toHaveAttribute("aria-expanded", "false");
  await page.getByRole("button", { name: "Clear the filters" }).click();
  await expect(page).toHaveURL(/\/indicators$/);
});

test("a trusted domain quiets the notice, and the result says so", async ({ page }) => {
  const name = unique();
  await page.goto("/indicators");
  await goTo(page, "Trusted domains");
  await page.getByLabel("Domain", { exact: true }).fill("gmail.com");
  await page.getByLabel("Reason").fill("Our mailing service");
  await page.getByRole("button", { name: "Trust this domain" }).click();
  await expect(page.getByRole("alert")).toContainText("cannot be trusted as a whole");
  await page.getByLabel("Domain", { exact: true }).fill(`${name}[.]test`);
  await page.getByRole("button", { name: "Trust this domain" }).click();
  const entry = page.getByRole("list", { name: "Domains" }).getByRole("listitem").filter({ hasText: name });
  await expect(entry).toContainText("Trusted until");
  await expect(entry).toContainText(/(89|90) days left/);
  await expect(page.getByRole("heading", { name: "What always stays" })).toBeVisible();
  await expectAccessible(page);
  await expectNoSideScroll(page);
  await screenshot(page, "allowlist");

  const bounce = [`Return-Path: <b@${name}.test>`];
  await examine(page, `First ${name}`, `https://${name}.test/a`, bounce);
  await expect(page.getByText(/Left out, because analysts trust the domain/)).toBeVisible();
  await examine(page, `Second ${name}`, `https://${name}.test/a`, bounce);
  await expect(page.getByText(/2 things it shares with other emails are not shown/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Also in other emails" })).toHaveCount(0);

  await page.goto("/allowlist");
  await entry.getByRole("button", { name: `Remove ${name}[.]test` }).click();
  await expect(entry.getByRole("button", { name: "Keep it" })).toBeFocused();
  await expectAccessible(page);
  await entry.getByRole("button", { name: "Keep it" }).click();
  await expect(entry.getByRole("button", { name: `Remove ${name}[.]test` })).toBeFocused();
  await page.keyboard.press("Enter");
  await entry.getByRole("button", { name: "Remove it" }).click();
  await expect(entry).toHaveCount(0);
  await expect(page.getByRole("status", { name: "Messages" })).toContainText(`${name}[.]test is not trusted any more.`);
});

test("a viewer has no indicators", async ({ page }) => {
  await signOut(page);
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
  await signIn(page, "viewer");
  await expect((await openMenu(page)).getByRole("link", { name: "Indicators" })).toHaveCount(0);
  for (const path of ["/indicators", "/allowlist"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("This page does not exist.");
  }
});
