import { readFileSync } from "node:fs";
import { type Page, expect, test } from "@playwright/test";
import { examineMany, expectAccessible, expectNoSideScroll, goTo, openMenu, signIn } from "./helpers";

async function examine(page: Page, subject: string) {
  await page.goto("/");
  const sample = readFileSync("../samples/phishing/credential-paypal.eml", "utf8");
  await page.locator('input[type="file"]').setInputFiles({
    name: "alert.eml",
    mimeType: "message/rfc822",
    buffer: Buffer.from(sample.replace(/^Subject: .*$/m, `Subject: ${subject}`)),
  });
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Risk: /, { timeout: 60_000 });
}

test("the dashboard counts examined emails and leads to them", async ({ page }) => {
  await signIn(page, "analyst");
  const subject = `Alert ${crypto.randomUUID()}`;
  await examine(page, subject);
  await goTo(page, "Dashboard");
  await expect(page.getByText(/rated High or Critical in the last 30 days/)).toBeVisible();
  await expect(page.getByRole("region", { name: "System" })).toHaveCount(0);
  await expectAccessible(page);
  await expectNoSideScroll(page);

  // The arrow keys read the chart, and Enter opens the emails of that day.
  const chart = page.getByRole("slider", { name: /^Emails per day/ });
  await chart.press("End");
  await expect(chart).toHaveAttribute("aria-valuetext", /: .*\d+ Critical/);
  await expectAccessible(page);
  await expectNoSideScroll(page);
  await chart.press("Home");
  await expect(chart).toHaveAttribute("aria-valuenow", "0");
  await page.getByText("Show as a table").click();
  await expect(page.getByRole("table").getByRole("row")).not.toHaveCount(1);
  await expectAccessible(page);
  await expectNoSideScroll(page);

  await page.getByRole("link", { name: "paypa1[.]test" }).click();
  await expect(page).toHaveURL(/\/history\?.*risk=CRITICAL&risk=HIGH&q=paypa1/);
  await expect(page.getByRole("link", { name: subject })).toBeVisible();
});

test("the period stays in the address, and an empty one says so", async ({ page }) => {
  await signIn(page, "analyst");
  await goTo(page, "Dashboard");
  await page.getByRole("button", { name: "90 days" }).click();
  await expect(page).toHaveURL(/days=90/);
  await page.goto("/dashboard?first_day=2020-01-01&last_day=2020-01-31");
  await expect(page.getByText("Nothing was examined from 1 Jan 2020 to 31 Jan 2020.")).toBeVisible();
  await expect(page.getByLabel("From (UTC)")).toHaveValue("2020-01-01");
  await expectAccessible(page);
  await page.goto("/dashboard?first_day=2021-01-01&last_day=2020-01-31");
  await expect(page.getByRole("alert")).toContainText("must not be after");
});

test("an administrator sees that the worker runs, and a viewer has no dashboard", async ({ page, browser }) => {
  await signIn(page, "administrator");
  await goTo(page, "Dashboard");
  const system = page.getByRole("region", { name: "System" });
  await expect(system).toContainText("Running", { timeout: 30_000 });
  await expect(system).toContainText("Not used");
  await expectAccessible(page);

  const viewer = await (await browser.newContext()).newPage();
  await signIn(viewer, "viewer");
  await expect((await openMenu(viewer)).getByRole("link", { name: "Dashboard" })).toHaveCount(0);
  await viewer.goto("/dashboard");
  await expect(viewer.getByRole("heading", { level: 1 })).toHaveText("This page does not exist.");
  await viewer.context().close();
});

const feed = (page: Page) => page.getByRole("region", { name: "Latest emails" });

/** Counts requests for the numbers of the current period, and whether they said that nobody is there. */
function watchStats(page: Page) {
  const alone: boolean[] = [];
  page.on("request", (r) => {
    if (/\/stats\?/.test(r.url())) alone.push(r.headers()["x-unattended"] === "1");
  });
  return alone;
}

test("a new email arrives by itself, and updates can be paused", async ({ page, context }) => {
  await page.clock.install();
  await signIn(page, "analyst");
  const other = await context.newPage();
  await examine(other, `First ${crypto.randomUUID()}`);

  // Other tests add emails too, so the feed asks only for the one of this test. The answer is real.
  const subject = `Fresh ${crypto.randomUUID()}`;
  await page.route(/\/api\/v1\/analyses\?.*sort=newest/, (route) =>
    route.continue({ url: `${route.request().url()}&q=${encodeURIComponent(subject)}` }),
  );
  await goTo(page, "Dashboard");
  await expect(page.getByText("Live", { exact: true })).toBeVisible();
  await expect(feed(page).getByRole("listitem")).toHaveCount(0);
  await examine(other, subject);
  await page.clock.fastForward(16_000);
  await expect(feed(page).getByRole("link", { name: subject })).toBeVisible();
  await expect(feed(page).getByRole("listitem")).toContainText(/Critical \d+ of 100/);
  await expect(page.getByText(/^Updated just now$/)).toBeVisible();
  await expectAccessible(page);
  await expectNoSideScroll(page);

  await page.getByRole("button", { name: "Pause updates" }).click();
  await expect(page.getByText("Paused", { exact: true })).toBeVisible();
  const asked = watchStats(page);
  await page.clock.fastForward(40_000);
  await page.waitForTimeout(500);
  expect(asked).toEqual([]);
  await page.getByRole("button", { name: "Resume updates" }).click();
  await page.clock.fastForward(16_000);
  await expect.poll(() => asked.length).toBeGreaterThan(0);
  expect(asked).not.toContain(true);

  // Nobody has touched the page for a while: these requests must not keep the session alive.
  await expect(async () => {
    await page.clock.fastForward(16_000);
    expect(asked.at(-1)).toBe(true);
  }).toPass();
});

test("numbers that are loaded stay when a refresh fails", async ({ page }) => {
  await page.clock.install();
  await signIn(page, "analyst");
  await examine(page, `Stay ${crypto.randomUUID()}`);
  await goTo(page, "Dashboard");
  await expect(page.getByText(/rated High or Critical in the last 30 days/)).toBeVisible();
  await page.route("**/api/v1/stats?*", (route) => route.fulfill({ status: 502, body: "Bad gateway" }));
  await page.clock.fastForward(16_000);
  await expect(page.getByText("Not updating")).toBeVisible();
  await expect(page.getByRole("main").getByRole("alert")).toContainText("502");
  await expect(page.getByText(/rated High or Critical in the last 30 days/)).toBeVisible();
});

test("the chart follows one verdict, and the period is compared with the one before", async ({ page }) => {
  await signIn(page, "analyst");
  await examine(page, `Follow ${crypto.randomUUID()}`);
  await goTo(page, "Dashboard");
  // The database of the tests is new, so this is the real answer.
  await expect(page.getByText("None in the 30 days before")).toBeVisible();
  const verdicts = page.getByRole("group", { name: "Verdict in the chart" });
  const critical = verdicts.getByRole("button", { name: "Critical" });
  // With a single verdict there is nothing to choose, so make sure that there are two.
  if ((await critical.count()) === 0) {
    await page.goto("/");
    await page.locator('input[type="file"]').setInputFiles("../samples/legitimate/newsletter.eml");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Risk: /);
    await goTo(page, "Dashboard");
  }
  await critical.click();
  await expect(critical).toHaveAttribute("aria-pressed", "true");
  await expectAccessible(page);
  await page.getByRole("slider", { name: /^Emails per day/ }).press("End");
  await page.getByRole("slider", { name: /^Emails per day/ }).press("Enter");
  await expect(page).toHaveURL(/\/history\?first_day=[\d-]+&last_day=[\d-]+&risk=CRITICAL$/);
});

test("a date that does not exist in the address falls back to the usual period", async ({ page }) => {
  await signIn(page, "analyst");
  await page.goto("/dashboard?first_day=nonsense&last_day=2026-99-99");
  await expect(page.getByRole("heading", { level: 1, name: "Dashboard" })).toBeVisible();
  await expect(page.getByRole("button", { name: "30 days" })).toHaveAttribute("aria-pressed", "true");
});

/** Other tests add emails too, so the queue holds only those of this test. The answers are real. */
const ownQueue = (page: Page, id: string) =>
  page.route(/\/api\/v1\/analyses\?.*undecided=true/, (route) => route.continue({ url: `${route.request().url()}&q=${id}` }));

test("the newest email without a decision waits, and the next one follows", async ({ page }) => {
  await signIn(page, "analyst");
  // One after the other: emails examined at the same time can finish in any order.
  const id = await examineMany(page, 2, 1);
  await ownQueue(page, id);
  await goTo(page, "Dashboard");
  const waiting = page.getByRole("region", { name: /^Newest High or Critical email/ });
  await expect(waiting.getByRole("heading", { name: new RegExp(`${id} 2$`) })).toBeVisible();
  await expect(waiting).toContainText("1 more waits for a decision");
  await expect(waiting).toContainText("hxxp://login[.]test");
  await expect(waiting.locator('a[href*="login"]')).toHaveCount(0);
  // People see all findings before they decide.
  await expect(waiting.getByRole("radio")).toHaveCount(0);
  await expectAccessible(page);
  await expectNoSideScroll(page);

  for (const next of [`${id} 1`, null]) {
    await waiting.getByRole("link", { name: "Open the result" }).click();
    await page.getByRole("radio", { name: /^Phishing/ }).check();
    await page.getByLabel("Why?").fill("Reported by three people.");
    await page.getByRole("button", { name: "Save the verdict" }).click();
    await expect(page.getByRole("list", { name: "Verdicts of analysts" })).toContainText("Reported by three");
    await goTo(page, "Dashboard");
    if (next) await expect(waiting.getByRole("heading", { name: new RegExp(`${next}$`) })).toBeVisible();
    else await expect(waiting).toContainText("No High or Critical email waits for a decision.");
  }
  await expectAccessible(page);
});

test("before the first email the dashboard says how to start", async ({ page }) => {
  await signIn(page, "analyst");
  // Real answers: a period and a search without any email.
  await page.route(/\/api\/v1\/analyses\?limit=1$/, (route) => route.continue({ url: `${route.request().url()}&q=${crypto.randomUUID()}` }));
  await page.goto("/dashboard?first_day=2020-01-01&last_day=2020-01-31");
  await expect(page.getByRole("heading", { name: "No emails examined yet." })).toBeVisible();
  await expect(page.getByRole("group", { name: "Period" })).toHaveCount(0);
  await expectAccessible(page);
  await expectNoSideScroll(page);
  await page.getByRole("link", { name: "Examine your first email" }).click();
  await expect(page).toHaveURL(/\/$/);
});

test("nothing moves for people who asked for less", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await signIn(page, "analyst");
  await examineMany(page, 1);
  await goTo(page, "Dashboard");
  await expect(page.getByRole("link", { name: "Open the result" })).toBeVisible();
  await expect(page.getByRole("slider")).toBeVisible();
  const moving = () =>
    page.evaluate(() => document.getAnimations().filter((a) => a instanceof CSSAnimation).map((a) => (a as CSSAnimation).animationName));
  expect(await moving()).toEqual([]);
  await page.getByRole("button", { name: "7 days" }).click();
  expect(await moving()).toEqual([]);
});
