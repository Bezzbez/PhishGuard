import { type Page, expect, test } from "@playwright/test";
import { expectAccessible, expectNoSideScroll, goTo, openMenu, signIn } from "./helpers";

const crumbs = (page: Page) => page.getByRole("navigation", { name: "Breadcrumbs" });
const PAGES = [
  "Examine an email", "Dashboard", "Cases", "History", "Disagreements", "Indicators", "Trusted domains",
  "Rules", "Detection quality",
  "Users", "Audit log", "Settings",
];

test("the menu, the breadcrumbs and the browser tab use the same page names", async ({ page }) => {
  await signIn(page, "administrator");
  await expect((await openMenu(page)).getByRole("link")).toHaveText(PAGES);
  await expectAccessible(page);
  await page.reload();
  for (const name of [...PAGES.slice(1), "Examine an email"]) {
    await goTo(page, name);
    await expect(crumbs(page).locator("[aria-current]")).toHaveText(name);
    await expect(page).toHaveTitle(`${name} · PhishGuard`);
    await expectNoSideScroll(page);
  }
  await page.goto("/analyses/00000000-0000-0000-0000-000000000000");
  await expect(page).toHaveTitle("Result · PhishGuard");
  await crumbs(page).getByRole("link", { name: "History" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("History");
});

test("each role sees only its own menu", async ({ page, browser }) => {
  await signIn(page, "analyst");
  await expect((await openMenu(page)).getByRole("link")).toHaveText(PAGES.slice(0, 9));
  const viewer = await browser.newPage();
  await signIn(viewer, "viewer");
  await expect((await openMenu(viewer)).getByRole("link")).toHaveText(["Cases", "Analyses", "Rules", "Detection quality"]);
  await viewer.context().close();
});

test("only an administrator asks for the state of the worker", async ({ page, browser }) => {
  await page.route("**/api/v1/status", async (route) => {
    const answer = await route.fetch();
    await route.fulfill({ response: answer, json: { ...(await answer.json()), worker_running: false } });
  });
  await signIn(page, "administrator");
  await expect(page.getByRole("banner").getByText("Worker not running")).toBeVisible();
  await page.route("**/api/v1/status", (route) => route.fulfill({ status: 500, json: {} }));
  await page.reload();
  await expect(page.getByRole("banner").getByText("Worker state unknown")).toBeVisible();

  const analyst = await browser.newPage();
  const asked: string[] = [];
  analyst.on("request", (r) => asked.push(new URL(r.url()).pathname));
  await signIn(analyst, "analyst");
  await expect(analyst.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(analyst.getByText(/^Worker/)).toHaveCount(0);
  expect(asked).not.toContain("/api/v1/status");
  await analyst.context().close();
});

test("the menu works with the keyboard", async ({ page }, info) => {
  await signIn(page, "analyst");
  await page.goto("/history");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("History");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to the page" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("#page")).toBeFocused();
  if (info.project.name === "phone") {
    const button = page.getByRole("button", { name: "Menu", exact: true });
    await button.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("dialog", { name: "Menu" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(button).toBeFocused();
    return;
  }
  await page.getByRole("button", { name: "Narrow the menu" }).press("Enter");
  const wider = page.getByRole("button", { name: "Widen the menu" });
  await expect(wider).toBeFocused();
  await expectAccessible(page);
  await page.reload();
  await expect(wider).toBeVisible();
  await goTo(page, "Trusted domains");
  await wider.click();
  await expect(page.getByRole("heading", { name: "Investigate" })).toBeVisible();
});

test("Low never reads as safe, and a sender check that nobody verified never as passed", async ({ page }) => {
  await signIn(page, "analyst");
  await page.getByRole("button", { name: "Email source" }).click();
  await page.getByLabel(/Paste the full source/).fill(
    [
      "Authentication-Results: mx.example.net; spf=pass smtp.mailfrom=example.com",
      "From: Morgan <morgan@example.com>",
      "To: Sam <sam@example.com>",
      `Subject: Lunch ${Date.now()}`,
      "Date: Tue, 22 Dec 2026 10:00:00 +0000",
      "Message-ID: <1@example.com>",
      "Content-Type: text/plain",
      "",
      "Are you free for lunch on Thursday?",
    ].join("\r\n"),
  );
  await page.getByRole("button", { name: "Examine it" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Risk: Low");
  await expect(page.getByRole("note")).toHaveText(
    "Low means the rules found little or nothing. It does not mean the email is safe.",
  );
  const authentication = page.locator("details").filter({ has: page.getByText("Authentication", { exact: true }) });
  await expect(authentication.locator("summary")).toContainText("Not checked.");
  await authentication.locator("summary").click();
  await expect(authentication.getByRole("definition")).toHaveText(/^\s*Not checked The email itself claims “pass”\./);
  await expect(authentication).not.toContainText("PASS");
  await expectAccessible(page);
});
