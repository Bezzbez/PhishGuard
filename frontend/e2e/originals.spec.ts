import { type Page, expect, test } from "@playwright/test";
import { expectAccessible, expectNoSideScroll, goTo, signIn } from "./helpers";

const NAME = "Days to keep an email";

async function keepFor(page: Page, days: number) {
  await goTo(page, "Settings");
  const section = page.getByRole("region", { name: "Keep uploaded emails" });
  await section.getByLabel(NAME).fill(String(days));
  await section.getByRole("button", { name: "Save" }).click();
  return section;
}

async function upload(page: Page, name: string, email: string) {
  await goTo(page, "Examine an email");
  await page
    .locator('input[type="file"]')
    .setInputFiles({ name, mimeType: "message/rfc822", buffer: Buffer.from(email) });
  await expect(page).toHaveURL(/\/analyses\//);
  // The browser forgets its own copy of the file.
  await page.reload();
}

test("the setting explains itself and refuses impossible numbers", async ({ page }, info) => {
  await signIn(page, "administrator");
  const section = await keepFor(page, 91);
  await expect(section.getByText(/^Saved/)).toHaveCount(0);
  await expect(section.getByText(/without encryption/)).toBeVisible();
  await expectAccessible(page);
  await expectNoSideScroll(page);
  await section.scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath("setting.png"), fullPage: true });
});

// The phone layout is checked here with a small window.
test("a kept email is examined again, and turning the setting off deletes it @settings", async ({
  page,
}, info) => {
  await signIn(page, "administrator");
  const section = await keepFor(page, 7);
  await expect(section.getByText("Saved. New emails are kept for 7 days.")).toBeVisible();

  const mail =
    "From: Morgan <morgan@example.org>\nTo: sam@example.com\nSubject: Kept email\n" +
    "Date: Tue, 08 Dec 2026 09:15:00 +0000\n\nHi Sam, the meeting moved to Thursday.\n";
  await goTo(page, "Examine an email");
  await expect(page.getByText(/is kept for up to 7 days/)).toBeVisible();
  await upload(page, "kept.eml", mail);
  const first = page.url();
  const original = page.getByRole("group", { name: "The original email" });
  await expect(original.getByText(/^Original kept until/)).toBeVisible();
  for (const [name, width] of [["desktop", 1440], ["phone", 412]] as const) {
    await page.setViewportSize({ width, height: 900 });
    await expectAccessible(page);
    await expectNoSideScroll(page);
    await page.screenshot({ path: info.outputPath(`kept-${name}.png`) });
  }
  await original.getByRole("button", { name: "Delete the original" }).click();
  await expectNoSideScroll(page);
  await expectAccessible(page);
  await page.screenshot({ path: info.outputPath("confirm-phone.png") });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.screenshot({ path: info.outputPath("confirm-desktop.png") });
  await original.getByRole("button", { name: "Keep the original" }).click();

  await original.getByRole("button", { name: "Examine again" }).click();
  await expect(page).not.toHaveURL(first);
  await expect(page.getByText("kept.eml")).toBeVisible();
  await original.getByRole("button", { name: "Delete the original" }).click();
  await original.getByRole("button", { name: "Delete the original" }).click();
  await expect(page.getByText("The original kept here was deleted.")).toBeVisible();
  await page.reload();
  await expect(page.getByText("kept.eml")).toBeVisible();
  await expect(original).toHaveCount(0);

  // Emails attached to a kept email can be examined, but only from the outermost one: a
  // number in the result of an attached email would point at another email of the file.
  const around = (inner: string, subject: string) =>
    `From: Sam <sam@example.com>\nSubject: ${subject}\nContent-Type: multipart/mixed; ` +
    `boundary="${subject}"\n\n--${subject}\nContent-Type: message/rfc822\n\n${inner}\n--${subject}--\n`;
  await upload(page, "outer.eml", around(around(mail, "Middle"), "Outer"));
  const outer = page.url();
  await page.getByRole("button", { name: /^Examine “Middle”/ }).click();
  await expect(page).not.toHaveURL(outer);
  await expect(page.getByText("“Kept email” from Morgan")).toBeVisible();
  await expect(page.getByRole("button", { name: /^Examine “/ })).toHaveCount(0);
  await expect(page.getByText(/upload the attached email as its own file/)).toBeVisible();

  // The first analysis still has its own copy, until the setting is turned off.
  await page.goto(first);
  await expect(original).toBeVisible();
  await keepFor(page, 0);
  await expect(section.getByText(/All kept emails will be deleted now/)).toBeVisible();
  await expectAccessible(page);
  await page.screenshot({ path: info.outputPath("off.png"), fullPage: true });
  await section.getByRole("button", { name: "Delete them and save" }).click();
  await expect(section.getByText("Saved. No email is kept.")).toBeVisible();
  await goTo(page, "Examine an email");
  await expect(page.getByText(/The email is deleted after the analysis/)).toBeVisible();
  await page.goto(first);
  await expect(page.getByText("kept.eml")).toBeVisible();
  await expect(original).toHaveCount(0);

  await goTo(page, "Audit log");
  await expect(page.getByText("Examined a kept email again").first()).toBeVisible();
  await expect(page.getByText("Deleted a kept email").first()).toBeVisible();
});
