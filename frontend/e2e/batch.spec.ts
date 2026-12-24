import { readFileSync } from "node:fs";
import { type Page, expect, test } from "@playwright/test";
import { expectAccessible, expectNoSideScroll, signIn } from "./helpers";

// Many tests share two analysis workers, so the last email of a batch can wait for a while.
const WAIT = { timeout: 60_000 };

const file = (name: string, content: string) => ({
  name,
  mimeType: "message/rfc822",
  buffer: Buffer.from(content),
});
const note = (subject: string) =>
  `From: Ann <ann@example.com>\r\nTo: sam@example.org\r\nSubject: ${subject}\r\n\r\nSee you on Thursday.\r\n`;
const phishing = (subject: string) =>
  readFileSync("../samples/phishing/credential-paypal.eml", "utf8").replace(/^Subject: .*$/m, `Subject: ${subject}`);
const unique = () => crypto.randomUUID().slice(0, 8);
const choose = (page: Page, files: ReturnType<typeof file>[]) =>
  page.locator('input[type="file"]').setInputFiles(files);
const results = (page: Page) =>
  page.getByRole("list", { name: "Examined emails" }).getByRole("listitem");

test.beforeEach(async ({ page }) => {
  await signIn(page, "analyst");
});

test("several files become one case", async ({ page }) => {
  const id = unique();
  await choose(page, [
    file(`lunch-${id}.eml`, note(`Lunch ${id}`)),
    file(`copy-${id}.eml`, note(`Lunch ${id}`)),
    file(`photo-${id}.eml`, "nothing useful"),
    file(`alert-${id}.eml`, phishing(`Alert ${id}`)),
  ]);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(`lunch-${id}.eml and 3 more`);
  await expect(page.getByText("4 of 4 finished")).toBeVisible(WAIT);
  // The dangerous email was sent last and comes first. Equal files are examined once.
  await expect(results(page)).toHaveCount(2);
  await expect(results(page).first()).toContainText(`Alert ${id}`);
  await expect(results(page).last()).toContainText("equal files, examined once");
  await expect(page.getByRole("region", { name: "Without a result" })).toContainText("No email headers were found");
  await expect(page.getByText("of 2 emails examined is rated High or Critical.")).toBeVisible();
  await expectAccessible(page);
  await expectNoSideScroll(page);

  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download the summary as CSV" }).click();
  const summary = readFileSync(await (await download).path(), "utf8");
  expect(summary).toContain(`"alert-${id}.eml","done","CRITICAL"`);

  await page.getByRole("button", { name: "Select Critical and High" }).click();
  await page.getByRole("checkbox", { name: new RegExp(`lunch-${id}`) }).focus();
  await page.keyboard.press("Space");
  await expect(page.getByRole("heading", { name: "Open a case with 2 emails" })).toBeVisible();
  await expectAccessible(page);
  await page.getByLabel("Title").fill(`Batch case ${id}`);
  await page.getByRole("button", { name: "Open the case" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(`Batch case ${id}`);
  await expect(page.getByRole("heading", { name: "2 emails" })).toBeVisible();

  // The batch can be found again.
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Emails you submitted together:" })).toBeVisible();
  await expectAccessible(page);
  await expectNoSideScroll(page);
});

test("a CSV of emails is split on the server", async ({ page }) => {
  const id = unique();
  await page.getByText("A CSV of emails").click();
  await expect(page.getByText("Other columns are refused.")).toBeVisible();
  await expectAccessible(page);
  await expectNoSideScroll(page);
  await choose(page, [file("training.csv", "text,label\nhello,1\n")]);
  await expect(page.getByRole("alert")).toContainText("must hold the column names");
  const rows = [`"=1+1 ${id}","Verify your account within 24 hours at http://paypa1.test/login"`, `Lunch ${id},"See you, Sam"`];
  await choose(page, [file(`list-${id}.csv`, `subject,body\n${rows.join("\n")}\n`)]);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(`list-${id}.csv`);
  await expect(page.getByText("2 of 2 finished")).toBeVisible(WAIT);
  await expect(results(page)).toHaveCount(2);
  // The first click shows the preview, the second one the result.
  const row = results(page).last().getByRole("link");
  await row.click();
  await expect(row).toHaveAttribute("aria-current", "true");
  await page.goto((await row.getAttribute("href")) ?? "");
  await expect(page.getByText("Plain text has no headers.").first()).toBeVisible();
});

test("a failed upload can be sent again, and leaving is confirmed", async ({ page }) => {
  const id = unique();
  const held: (() => void)[] = [];
  let broken = true;
  await page.route("**/api/v1/analyses?batch_id=*", async (route) => {
    if (route.request().url().endsWith("position=1") && broken) return route.abort();
    if (broken) await new Promise<void>((resolve) => held.push(resolve));
    return route.continue();
  });
  await choose(page, [file("a.eml", note(`A ${id}`)), file("b.eml", note(`B ${id}`))]);
  await expect(page.getByText("1 file was not sent.")).toBeVisible();
  await expect(page.getByText("Keep this tab open")).toBeVisible();
  const question = page.waitForEvent("dialog");
  const leaving = page.goto("/history").catch(() => null);
  const dialog = await question;
  expect(dialog.type()).toBe("beforeunload");
  await dialog.dismiss();
  await leaving;
  broken = false;
  for (const release of held) release();
  await page.getByRole("button", { name: "Send again" }).click();
  await expect(page.getByText("2 of 2 finished")).toBeVisible(WAIT);
  await expect(page.getByText("was not sent")).toHaveCount(0);
});

test("emails that never arrived are named", async ({ page }) => {
  // The server says so after two minutes without news. The page only has to show it.
  await page.route("**/api/v1/batches/*", (route) =>
    route.fulfill({
      json: {
        id: "00000000-0000-0000-0000-000000000001",
        created_at: "2026-12-23T10:00:00Z",
        name: "a.eml and 1 more",
        submitted_by: "Test analyst",
        items: [
          { position: 0, name: "a.eml", state: "deleted", error: null, analysis: null },
          { position: 1, name: "b.eml", state: "missing", error: null, analysis: null },
        ],
      },
    }),
  );
  await page.goto("/batches/00000000-0000-0000-0000-000000000001");
  await expect(page.getByRole("alert")).toContainText("1 email never arrived");
  await expect(page.getByText("Never arrived. Not examined.")).toBeVisible();
  await expect(page.getByText("The analysis was deleted.")).toBeVisible();
  await expectAccessible(page);
  await expectNoSideScroll(page);
});

test("files that cannot be submitted together are refused", async ({ page }) => {
  await choose(page, [file("a.eml", "x"), file("list.csv", "x")]);
  await expect(page.getByRole("alert")).toContainText("Choose it alone");
  await choose(page, Array.from({ length: 101 }, (_, i) => file(`${i}.eml`, "x")));
  await expect(page.getByRole("alert")).toContainText("You chose 101.");
  await page.goto("/batches/00000000-0000-0000-0000-000000000002");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("This batch cannot be shown.");
});
