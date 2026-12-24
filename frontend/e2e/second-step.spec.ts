import { createHmac } from "node:crypto";
import { type Browser, type Page, expect, test } from "@playwright/test";
import { expectAccessible, expectNoSideScroll, goTo, openMenu, signIn, signOut } from "./helpers";

const WORDS = "several unrelated words";

/** What the app on the phone shows, `ahead` periods of 30 seconds from now. A code works only once. */
function code(key: string, ahead = 0): string {
  let bits = "";
  for (const letter of key.replaceAll(" ", "")) {
    bits += "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567".indexOf(letter).toString(2).padStart(5, "0");
  }
  const secret = Buffer.from((bits.match(/.{8}/g) ?? []).map((byte) => parseInt(byte, 2)));
  const time = Buffer.alloc(8);
  time.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30_000) + ahead));
  const hash = createHmac("sha1", secret).update(time).digest();
  const at = (hash.at(-1) ?? 0) & 15;
  return String((hash.readUInt32BE(at) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}

/** Adds a person through the Users page and returns a page where they are signed in. */
async function newPerson(admin: Page, browser: Browser, email: string, role: string) {
  await signIn(admin, "administrator");
  await goTo(admin, "Users");
  await admin.getByLabel("Name", { exact: true }).fill(email.split("@")[0] ?? "");
  await admin.getByLabel("Email address").fill(email);
  await admin.getByRole("radio", { name: new RegExp(`^${role}`) }).check();
  await admin.getByRole("button", { name: "Add and get a password link" }).click();
  const link = await admin.getByText(/\/set-password#/).innerText();
  const context = await browser.newContext({ viewport: admin.viewportSize() });
  const page = await context.newPage();
  await page.goto(link);
  await page.getByLabel("New password").fill(WORDS);
  await page.getByLabel("Repeat it").fill(WORDS);
  await page.getByRole("button", { name: "Save the password" }).click();
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
  return page;
}

/** From the password question to the recovery codes. */
async function setUp(page: Page) {
  await page.getByLabel("Your password").fill(WORDS);
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("img", { name: /QR code/ })).toBeVisible();
  const key = await page.getByText(/^([A-Z2-7]{4} )+[A-Z2-7]{1,4}$/).innerText();
  await expectAccessible(page);
  await expectNoSideScroll(page);
  await page.getByLabel(/Enter the 6-digit code/).fill(code(key, -1));
  await page.getByRole("button", { name: "Turn it on" }).click();
  await expect(page.getByRole("heading", { name: "Save your recovery codes" })).toBeVisible();
  const codes = await page.getByRole("region", { name: "Save your recovery codes" }).getByRole("listitem").allInnerTexts();
  expect(codes).toHaveLength(10);
  await expectAccessible(page);
  await expectNoSideScroll(page);
  await page.getByRole("button", { name: "I have saved them" }).click();
  return { key, codes };
}

async function password(page: Page, email: string) {
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password").fill(WORDS);
  await page.getByRole("button", { name: "Sign in" }).click();
}

test("a person adds a second step, signs in with it, and loses the phone", async ({ page, browser }, info) => {
  test.slow();
  const email = `step-${info.project.name}-${info.retry}-${Date.now()}@example.com`;
  const person = await newPerson(page, browser, email, "Analyst");
  await signIn(person, email, WORDS);
  await (await openMenu(person)).page().getByRole("link", { name: /^Your account/ }).click();
  await expect(person.getByText("The second step is off.")).toBeVisible();
  await expectAccessible(person);
  await person.getByRole("button", { name: "Set it up" }).click();
  const { key, codes } = await setUp(person);
  await expect(person.getByText("The second step is on.")).toBeVisible();
  await expect(person.getByText("You have 10 unused recovery codes.")).toBeVisible();
  await expectAccessible(person);
  await expectNoSideScroll(person);

  await signOut(person);
  await password(person, email);
  const ask = person.getByLabel("6-digit code from your authenticator app");
  await expect(ask).toBeVisible();
  await expectAccessible(person);
  await ask.fill(code(key, 40));
  await person.getByRole("button", { name: "Sign in" }).click();
  await expect(person.getByRole("alert")).toBeVisible();
  await ask.fill(code(key));
  await person.getByRole("button", { name: "Sign in" }).click();
  await expect(person.getByRole("navigation", { name: "Breadcrumbs" })).toBeVisible();

  await signOut(person);
  await password(person, email);
  await person.getByRole("button", { name: /Use a recovery code/ }).click();
  await person.getByLabel("Recovery code", { exact: true }).fill(codes[0] ?? "");
  await person.getByRole("button", { name: "Sign in" }).click();
  await expect(person.getByRole("navigation", { name: "Breadcrumbs" })).toBeVisible();
  await person.goto("/account");
  await expect(person.getByText("You have 9 unused recovery codes.")).toBeVisible();

  // An administrator removes the step, which also signs the person out.
  await page.reload();
  const row = page.getByRole("listitem").filter({ hasText: email });
  await expect(row.getByText("Second sign-in step on")).toBeVisible();
  await row.getByRole("button", { name: "Lost phone" }).click();
  await expectAccessible(page);
  await row.getByRole("button", { name: /remove the step/ }).click();
  await expect(row.getByText("Second sign-in step on")).toHaveCount(0);
  await person.reload();
  await signIn(person, email, WORDS);
  await person.context().close();
});

test("a person turns the second step off with a code", async ({ page, browser }, info) => {
  const email = `off-${info.project.name}-${info.retry}-${Date.now()}@example.com`;
  const person = await newPerson(page, browser, email, "Viewer");
  await signIn(person, email, WORDS);
  await person.goto("/account");
  await person.getByRole("button", { name: "Set it up" }).click();
  const { key } = await setUp(person);
  await person.getByRole("button", { name: "Create new recovery codes" }).click();
  await person.getByLabel("6-digit code from the app").fill(code(key));
  await person.getByRole("button", { name: "Create new codes" }).click();
  await person.getByRole("button", { name: "I have saved them" }).click();
  await person.getByRole("button", { name: "Turn it off" }).click();
  await person.getByLabel("6-digit code from the app").fill(code(key, 1));
  await person.getByRole("button", { name: "Turn it off" }).click();
  await expect(person.getByText("The second step is off.")).toBeVisible();
  await person.context().close();
});

test("an administrator requires the second step for everyone @settings", async ({ page, browser }, info) => {
  const stamp = `${info.retry}-${Date.now()}`;
  const viewer = await newPerson(page, browser, `must-${stamp}@example.com`, "Viewer");
  await signIn(viewer, `must-${stamp}@example.com`, WORDS);
  const chief = await browser.newPage();
  const helper = await newPerson(chief, browser, `chief-${stamp}@example.com`, "Administrator");
  await signIn(helper, `chief-${stamp}@example.com`, WORDS);

  const section = helper.getByRole("region", { name: "Require a second sign-in step" });
  await helper.goto("/settings");
  await section.getByLabel("Require it for everyone").check();
  await section.getByRole("button", { name: "Save" }).click();
  await expect(section.getByRole("alert")).toBeVisible();
  await helper.goto("/account");
  await helper.getByRole("button", { name: "Set it up" }).click();
  await setUp(helper);
  await helper.goto("/settings");
  await section.getByLabel("Require it for everyone").check();
  await section.getByRole("button", { name: "Save" }).click();
  await expect(section.getByText("Saved. Everyone needs a second step now.")).toBeVisible();
  await expectAccessible(helper);
  try {
    // Already signed in, and stopped at the next click.
    await goTo(viewer, "Analyses");
    await expect(viewer.getByRole("heading", { name: "Add a second step." })).toBeVisible();
    await expect(viewer.getByRole("navigation")).toHaveCount(0);
    await expectAccessible(viewer);
    await setUp(viewer);
    await expect(viewer.getByRole("navigation", { name: "Breadcrumbs" })).toBeVisible();
    await viewer.goto("/account");
    await expect(viewer.getByText("Your administrator requires it for everyone.")).toBeVisible();
    await expect(viewer.getByRole("button", { name: "Turn it off" })).toHaveCount(0);
  } finally {
    await section.getByLabel("Require it for everyone").uncheck();
    await section.getByRole("button", { name: "Save" }).click();
    await expect(section.getByText("Saved. Everyone chooses for themselves.")).toBeVisible();
  }
  for (const opened of [viewer, helper]) await opened.context().close();
  await chief.close();
});
