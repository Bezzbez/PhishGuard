import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";

// Many tests share two analysis workers, so the last email of a batch can wait for a while.
const WAIT = { timeout: 60_000 };

const file = (name: string, content: string) => ({
  name,
  mimeType: "message/rfc822",
  buffer: Buffer.from(content),
});

test("an analyst goes from a batch upload to a closed case with a report", async ({ page }) => {
  const id = crypto.randomUUID().slice(0, 8);
  const phishing = readFileSync("../samples/phishing/credential-paypal.eml", "utf8");
  await signIn(page, "analyst");
  await page.locator('input[type="file"]').setInputFiles([
    file(`one-${id}.eml`, phishing.replace(/^Subject: .*$/m, `Subject: First ${id}`)),
    file(`two-${id}.eml`, phishing.replace(/^Subject: .*$/m, `Subject: Second ${id}`)),
  ]);
  await expect(page.getByText("2 of 2 finished")).toBeVisible(WAIT);
  await page.getByRole("button", { name: "Select Critical and High" }).click();
  await page.getByLabel("Title").fill(`Campaign ${id}`);
  await page.getByRole("button", { name: "Open the case" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(`Campaign ${id}`);
  await expect(page.getByRole("heading", { name: "2 emails" })).toBeVisible();
  const address = page.url();

  // Each email shows that the other one uses the same link, and gets a verdict.
  await page.getByRole("link", { name: `First ${id}` }).click();
  await page.getByRole("link", { name: "Open the result" }).click();
  await expect(page.getByText(`Second ${id}`).first()).toBeVisible();
  await page.getByRole("radio", { name: /^Phishing/ }).check();
  await page.getByLabel("Why?").fill(`Fake sign-in page ${id}`);
  await page.getByRole("button", { name: "Save the verdict" }).click();
  await expect(page.getByRole("list", { name: "Verdicts of analysts" })).toContainText(id);

  await page.goto(address);
  await page.getByLabel("Add a note").fill(`Domain blocked ${id}`);
  await page.getByRole("button", { name: "Add the note" }).click();
  await expect(page.getByRole("region", { name: "Notes" })).toContainText(`Domain blocked ${id}`);
  for (const move of ["Start the review", "Mark as reviewed", "Close the case"]) {
    await page.getByRole("button", { name: move }).click();
  }
  await expect(page.getByRole("button", { name: "Reopen the case" })).toBeVisible();

  const started = page.waitForEvent("download");
  await page.getByRole("button", { name: "Report", exact: true }).click();
  await page.getByRole("link", { name: "Download as JSON" }).click();
  const report = readFileSync(await (await started).path(), "utf8");
  for (const text of ["First", "Second", "Campaign", "Fake sign-in page", "Domain blocked"]) {
    expect(report).toContain(`${text} ${id}`);
  }
  expect(report).toMatch(/"status": ?"closed"/i);
});
