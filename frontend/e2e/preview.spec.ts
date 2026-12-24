import { type Page, expect, test } from "@playwright/test";
import { examineMany, expectAccessible, expectNoSideScroll, signIn, suspicious } from "./helpers";

const rows = (page: Page) => page.getByRole("list", { name: "Analyses" }).getByRole("link");
/** Beside the list on a desktop, over the page on a phone. */
const panel = (page: Page) => page.getByRole("complementary", { name: "Preview" }).or(page.getByRole("dialog", { name: "Preview" }));
const place = (page: Page, text: string) => expect(panel(page).getByRole("heading", { name: `Preview, ${text} on this page` })).toBeVisible();

test("a click shows the email in the list, and the address keeps it", async ({ page }) => {
  await signIn(page, "analyst");
  const id = await examineMany(page, 3);
  await page.goto(`/history?q=${id}`);
  await rows(page).first().click();
  await place(page, "1 of 3");
  await expect(panel(page).getByText("Your password will stop working")).toBeVisible();
  await expect(panel(page)).toContainText("hxxp://login[.]test");
  await expect(panel(page).getByRole("link", { name: "Open the result" })).toBeInViewport();
  await expect(panel(page).locator('a[href*="login"]')).toHaveCount(0);
  await expectAccessible(page);
  await expectNoSideScroll(page);

  await panel(page).getByRole("button", { name: "Next email" }).click();
  await place(page, "2 of 3");
  await expect(panel(page).getByRole("button", { name: "Next email" })).toBeFocused();
  await page.reload();
  await place(page, "2 of 3");
  await panel(page).getByRole("button", { name: "Next email" }).click();
  await place(page, "3 of 3");
  await expect(panel(page).getByRole("button", { name: "Next email" })).toBeDisabled();

  await panel(page).getByRole("link", { name: "Open the result" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Risk: /);
  await page.goBack();
  await place(page, "3 of 3");
  await panel(page).getByRole("button", { name: "Close the preview" }).click();
  await expect(panel(page)).toHaveCount(0);
  await expect(rows(page).nth(2)).toBeFocused();
});

test("Back closes the preview, and other filters drop it", async ({ page }) => {
  await signIn(page, "analyst");
  const id = await examineMany(page, 2);
  await page.goto(`/history?q=${id}`);
  await rows(page).first().click();
  await place(page, "1 of 2");
  await panel(page).getByRole("button", { name: "Next email" }).click();
  await place(page, "2 of 2");
  await page.goBack();
  await expect(panel(page)).toHaveCount(0);
  await expect(page).toHaveURL(`/history?q=${id}`);

  const open = new URL(page.url());
  open.searchParams.set("open", (await rows(page).first().getAttribute("href"))?.split("/").pop() ?? "");
  await page.goto(open.href);
  await place(page, "1 of 2");
  await page.keyboard.press("Escape");
  // Escape may already be closing it, so the button can disappear at any moment.
  await expect(async () => {
    const close = panel(page).getByRole("button", { name: "Close the preview" });
    if (await close.isVisible()) await close.click({ timeout: 1000 });
    await expect(panel(page)).toHaveCount(0, { timeout: 1000 });
  }).toPass({ timeout: 20_000 });
  await page.getByRole("button", { name: "Critical" }).click();
  await expect(page).not.toHaveURL(/open=/);
  await expect(page).toHaveURL(new RegExp(`q=${id}`));
});

test("the keyboard moves through the list", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "A phone has no keyboard");
  await signIn(page, "analyst");
  const id = await examineMany(page, 3);
  await page.goto(`/history?q=${id}`);
  await rows(page).first().focus();
  await page.keyboard.press("ArrowDown");
  await expect(rows(page).nth(1)).toBeFocused();
  await expect(panel(page)).toHaveCount(0);
  await page.keyboard.press("Enter");
  await place(page, "2 of 3");
  await page.keyboard.press("j");
  await place(page, "3 of 3");
  await page.keyboard.press("ArrowDown");
  await place(page, "3 of 3");
  await page.keyboard.press("Home");
  await place(page, "1 of 3");
  await expect(rows(page).first()).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(panel(page)).toHaveCount(0);
  await expect(rows(page).first()).toBeFocused();
  // Ctrl opens the result itself in a new tab.
  const tab = page.context().waitForEvent("page");
  await rows(page).first().click({ modifiers: ["ControlOrMeta"] });
  await expect((await tab).getByRole("heading", { level: 1 })).toHaveText(/^Risk: /);
  await expect(panel(page)).toHaveCount(0);
  // Letters in the search box are only text.
  await page.getByRole("searchbox").press("j");
  await expect(panel(page)).toHaveCount(0);

  await rows(page).first().focus();
  await page.keyboard.press("Enter");
  await place(page, "1 of 3");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Risk: /);
});

test("a smaller window shows the preview over the page", async ({ page }) => {
  await page.setViewportSize({ width: 820, height: 1180 });
  await signIn(page, "analyst");
  const id = await examineMany(page, 2);
  await page.goto(`/history?q=${id}`);
  await rows(page).first().click();
  await expect(page.getByRole("dialog", { name: "Preview" })).toBeVisible();
  await page.keyboard.press("j");
  await place(page, "2 of 2");
  await expectAccessible(page);
  await expectNoSideScroll(page);
  await page.keyboard.press("Escape");
  await expect(panel(page)).toHaveCount(0);
  await expect(rows(page).nth(1)).toBeFocused();
});

test("a decision is marked as a person's, and actions are confirmed", async ({ page }) => {
  await signIn(page, "analyst");
  const id = await examineMany(page, 1);
  const messages = page.getByRole("status", { name: "Messages" });
  await page.goto(`/history?q=${id}`);
  await rows(page).first().click();
  await panel(page).getByRole("link", { name: "Open the result" }).click();
  await page.getByRole("radio", { name: /^Phishing/ }).check();
  await page.getByLabel("Why?").fill("The bank confirmed it is fake.");
  await page.getByRole("button", { name: "Save the verdict" }).click();
  await expect(messages).toContainText("Your decision is saved: Phishing.");
  await expectAccessible(page);
  await page.goto(`/history?q=${id}`);
  await expect(page.getByRole("list", { name: "Analyses" })).toContainText("Decided by a person: Phishing");
  await rows(page).first().click();
  await expect(panel(page)).toContainText("Decided by Test analyst: Phishing");
  await expect(panel(page).getByRole("radio")).toHaveCount(0);
  await panel(page).getByRole("link", { name: "Open the result" }).click();
  await page.getByRole("button", { name: "Delete" }).click();
  await page.getByRole("button", { name: "Delete it" }).click();
  await expect(messages).toContainText("The analysis was deleted.");
  await messages.getByRole("button", { name: "Close the message" }).click();
  await expect(messages).toHaveText("");
});

test("a viewer cannot preview an email that is not shared", async ({ page, browser }) => {
  await signIn(page, "analyst");
  const id = await examineMany(page, 1);
  const { items } = await (await page.request.get(`/api/v1/analyses?q=${id}`)).json();
  const context = await browser.newContext({ baseURL: new URL(page.url()).origin });
  const viewer = await context.newPage();
  await signIn(viewer, "viewer");
  await viewer.goto(`/history?q=${id}&open=${items[0].id}`);
  await expect(panel(viewer).getByRole("alert")).toBeVisible();
  await expect(viewer.getByText("Password expires today")).toHaveCount(0);
  await expect(viewer.getByText("stop working")).toHaveCount(0);
  await context.close();
});

const NAMES = ["light", "mark", "grow-x", "draw", "trace"];

/** Notes every animation of the opening, with the moment it ends. */
async function watchOpening(page: Page) {
  await page.addInitScript(() => {
    const seen: { name: string; end: number }[] = [];
    Object.assign(window, { seen });
    addEventListener("animationstart", (event) => {
      const element = event.target as Element;
      if (!element.closest(".opening")) return;
      for (const a of element.getAnimations())
        if ((a as CSSAnimation).animationName === event.animationName)
          seen.push({ name: event.animationName, end: Number(a.effect?.getComputedTiming().endTime) });
    });
  });
  return async () => {
    await page.waitForTimeout(1300);
    const all = await page.evaluate(() => (window as unknown as { seen: { name: string; end: number }[] }).seen.splice(0));
    return all.filter((a) => NAMES.includes(a.name));
  };
}

async function upload(page: Page, id: string) {
  await page.goto("/");
  await page.locator('input[type="file"]').setInputFiles({ name: "note.eml", mimeType: "message/rfc822", buffer: suspicious(id) });
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Risk: /);
}

test("a new result opens with one short movement, once", async ({ page }) => {
  const opening = await watchOpening(page);
  await signIn(page, "analyst");
  await upload(page, crypto.randomUUID());
  const seen = await opening();
  expect(seen.map((a) => a.name)).toEqual(expect.arrayContaining(["light", "mark", "grow-x"]));
  expect(Math.max(...seen.map((a) => a.end))).toBeLessThan(1000);
  await page.getByRole("navigation", { name: "Breadcrumbs" }).getByRole("link", { name: "History" }).click();
  await page.goBack();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Risk: /);
  expect(await opening()).toEqual([]);
});

test("a new result opens without movement for people who asked for less", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const opening = await watchOpening(page);
  await signIn(page, "analyst");
  await upload(page, crypto.randomUUID());
  expect(await opening()).toEqual([]);
});

test("a filter keeps the focus when it closes the preview", async ({ page }) => {
  await signIn(page, "analyst");
  const id = await examineMany(page, 2);
  await page.goto(`/history?q=${id}`);
  await page.getByRole("list", { name: "Analyses" }).getByRole("link").first().click();
  await expect(page).toHaveURL(/open=/);
  if ((page.viewportSize()?.width ?? 0) < 1280) return;
  const mine = page.getByRole("button", { name: "High", exact: true });
  await mine.focus();
  await page.keyboard.press("Enter");
  await expect(page).not.toHaveURL(/open=/);
  await expect(mine).toBeFocused();
});
