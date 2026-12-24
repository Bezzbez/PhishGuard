import { type Page, expect, test } from "@playwright/test";
import { expectAccessible, expectNoSideScroll, goTo, openMenu, PASSWORD, signIn, signOut } from "./helpers";

test("an administrator adds a user, who chooses a password and signs in", async ({
  page,
  browser,
}, info) => {
  const email = `ann-${info.project.name}-${info.retry}@example.com`;
  await signIn(page, "administrator");
  await goTo(page, "Users");
  await page.getByLabel("Name", { exact: true }).fill("Ann Example");
  await page.getByLabel("Email address").fill(email);
  await page.getByRole("button", { name: "Add and get a password link" }).click();
  const link = await page.getByText(/\/set-password#/).innerText();
  await expectAccessible(page);
  await expectNoSideScroll(page);

  const other = await browser.newContext();
  const ann = await other.newPage();
  await ann.goto(link);
  await ann.getByLabel("New password").fill("several unrelated words");
  await ann.getByLabel("Repeat it").fill("several unrelated wards");
  await ann.getByRole("button", { name: "Save the password" }).click();
  await expect(ann.getByRole("alert")).toHaveText("The two passwords are different.");
  await expectAccessible(ann);
  await ann.getByLabel("Repeat it").fill("several unrelated words");
  await ann.getByRole("button", { name: "Save the password" }).click();
  await expect(ann.getByRole("button", { name: "Sign in" })).toBeVisible();
  await signIn(ann, email, "several unrelated words");
  await expect(ann.getByText("Put the email on the table.")).toBeVisible();
  await expect((await openMenu(ann)).getByRole("link", { name: "Users" })).toHaveCount(0);
  await other.close();
});

test("a wrong password is refused, and signing out ends the session", async ({ page }) => {
  await page.goto("/");
  await expectAccessible(page);
  await page.getByLabel("Email address").fill("nobody@example.com");
  await page.getByLabel("Password").fill("wrong");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toHaveText("The email address or password is wrong.");
  await signIn(page, "viewer", PASSWORD);
  await expect(page.getByRole("heading", { level: 1, name: "Cases" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { level: 1, name: "Cases" })).toBeVisible();
  await signOut(page);
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
});

test("the audit log shows what happened", async ({ page }) => {
  await signIn(page, "administrator");
  await goTo(page, "Audit log");
  await expect(page.getByText("Signed in").first()).toBeVisible();
  await expectAccessible(page);
  await expectNoSideScroll(page);
});

test("an expired session returns to the sign-in form", async ({ page, context }) => {
  await signIn(page, "administrator");
  await context.clearCookies();
  await goTo(page, "Users");
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
});

/** Signs in without loading the page again, as someone else would on a shared computer. */
async function fillSignIn(page: Page, role: string) {
  await page.getByLabel("Email address").fill(`${role}@example.com`);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
}

test("after a session ends, the next person sees nothing of the one before", async ({ page, context }) => {
  await signIn(page, "analyst");
  const subject = `Private ${crypto.randomUUID()}`;
  await page.locator('input[type="file"]').setInputFiles({
    name: "note.eml",
    mimeType: "message/rfc822",
    buffer: Buffer.from(`From: Ann <ann@example.com>\r\nSubject: ${subject}\r\n\r\nHello.\r\n`),
  });
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Risk: /);
  await expect(page.getByText(subject).first()).toBeVisible();
  await context.clearCookies();
  await goTo(page, "Cases");
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();

  // Notes the subject even when it is on the screen for one moment only.
  await page.evaluate((text) => {
    const seen = () => {
      if (document.body.textContent.includes(text)) document.documentElement.dataset.leak = "yes";
    };
    new MutationObserver(seen).observe(document.body, { subtree: true, childList: true, characterData: true });
  }, subject);
  await fillSignIn(page, "viewer");
  await expect(page.getByRole("heading", { level: 1, name: "Cases" })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("This analysis cannot be shown.");
  expect(await page.evaluate(() => document.documentElement.dataset.leak)).toBeUndefined();
});

test("signing out works when the session is already over", async ({ page, context }) => {
  await signIn(page, "analyst");
  await context.clearCookies();
  await signOut(page);
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("signing out in one tab ends the others too", async ({ page, context }) => {
  await signIn(page, "analyst");
  const second = await context.newPage();
  await second.goto("/history");
  await expect(second.getByRole("heading", { level: 1, name: "History" })).toBeVisible();
  await signOut(page);
  await expect(second.getByRole("button", { name: "Sign in" })).toBeVisible();
});

test("a browser that refuses the cookie gets an explanation", async ({ page }) => {
  await page.route("**/api/v1/auth/me", (route) =>
    route.fulfill({ status: 401, json: { code: "sign_in_required", message: "Sign in.", request_id: "x" } }),
  );
  await page.goto("/");
  await fillSignIn(page, "viewer");
  await expect(page.getByRole("alert")).toContainText("this browser did not keep it");
});

test("a corrected password link works in the same tab", async ({ page }) => {
  await page.goto("/set-password");
  await expect(page.getByText("This link is incomplete.")).toBeVisible();
  const open = (token: string) => page.evaluate((t) => { window.location.hash = t; }, token);
  await open("old-token");
  await page.getByLabel("New password").fill("typed for the old link");
  await open("new-token");
  await expect(page.getByLabel("New password")).toHaveValue("");
  await page.getByLabel("New password").fill("several unrelated words");
  await page.getByLabel("Repeat it").fill("several unrelated words");
  const sent = page.waitForRequest("**/auth/password-reset");
  await page.getByRole("button", { name: "Save the password" }).click();
  expect((await sent).postDataJSON()).toMatchObject({ token: "new-token" });
});

test("a failed check in the background keeps what is on the screen", async ({ page }) => {
  await page.clock.install();
  await signIn(page, "analyst");
  await page.getByRole("button", { name: "Plain text" }).click();
  const box = page.getByRole("textbox", { name: /Paste the message/ });
  await box.fill("Typed for ten minutes");
  await page.route("**/api/v1/auth/me", (route) => route.fulfill({ status: 502, body: "Bad gateway" }));
  await page.clock.fastForward("06:00");
  const failed = page.waitForResponse("**/api/v1/auth/me");
  // What the browser does when someone comes back to this tab.
  await page.evaluate(() => window.dispatchEvent(new Event("visibilitychange")));
  expect((await failed).status()).toBe(502);
  await page.clock.runFor(1000);
  await expect(box).toHaveValue("Typed for ten minutes");
});

test("the arrow keys do not change a role, only the button does", async ({ page }, info) => {
  await signIn(page, "administrator");
  await goTo(page, "Users");
  const name = `Role ${info.project.name} ${info.retry}`;
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByLabel("Email address").fill(`role-${info.project.name}-${info.retry}@example.com`);
  await page.getByRole("radio", { name: /^Viewer/ }).check();
  await page.getByRole("button", { name: "Add and get a password link" }).click();
  const role = page.getByRole("combobox", { name: `Role of ${name}` });
  await expect(role).toHaveValue("viewer");

  const changes: string[] = [];
  page.on("request", (r) => r.method() === "PATCH" && changes.push(r.postData() ?? ""));
  await role.focus();
  await role.press("ArrowDown");
  await expect(role).toHaveValue("analyst");
  await expect(role).toBeFocused();
  await expectAccessible(page);
  await expectNoSideScroll(page);
  await role.press("ArrowUp");
  const save = page.getByRole("button", { name: `Change role of ${name}` });
  await expect(save).toHaveCount(0);
  expect(changes).toEqual([]);

  await role.press("ArrowDown");
  await save.click();
  await expect(save).toHaveCount(0);
  await expect(role).toBeFocused();
  expect(changes).toEqual(['{"role":"analyst"}']);
  await page.reload();
  await expect(role).toHaveValue("analyst");
});
