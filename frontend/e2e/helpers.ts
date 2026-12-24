import AxeBuilder from "@axe-core/playwright";
import { randomUUID } from "node:crypto";
import { type Page, expect } from "@playwright/test";

/** The password of the users that backend/tests/e2e_server.py creates. */
export const PASSWORD = "correct horse battery staple";

export async function signIn(page: Page, role: string, password = PASSWORD) {
  await page.goto("/");
  await page.getByLabel("Email address").fill(role.includes("@") ? role : `${role}@example.com`);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("navigation", { name: "Breadcrumbs" })).toBeVisible();
}

/** The menu of this screen size. On a phone it opens from the bar at the top. */
export async function openMenu(page: Page) {
  const button = page.getByRole("button", { name: "Menu", exact: true });
  const menu = page.getByRole("navigation", { name: "Pages", exact: true });
  await expect(button.or(menu).first()).toBeVisible();
  if (!(await menu.isVisible())) await button.click();
  return menu;
}

export async function goTo(page: Page, name: string) {
  await (await openMenu(page)).getByRole("link", { name, exact: true }).click();
}

export async function signOut(page: Page) {
  await openMenu(page);
  await page.getByRole("button", { name: "Sign out" }).click();
}

export async function expectAccessible(page: Page) {
  // A row that is still fading in has less contrast for a moment. Judge the page that people read.
  await page.emulateMedia({ reducedMotion: "reduce" });
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  await page.emulateMedia({ reducedMotion: null });
  // A ruler block is as wide as its points. WCAG 2.5.8 allows a small target when the page has
  // an equivalent one, and every finding also has a full-size button in the list.
  const real: string[] = [];
  for (const violation of violations) {
    for (const node of violation.nodes) {
      const target = node.target.join(" ");
      const inRuler = page.getByRole("region", { name: "How the score adds up" });
      const exempt =
        violation.id === "target-size" &&
        (await inRuler.locator(target).count()) > 0;
      if (!exempt) real.push(`${violation.id}: ${target}`);
    }
  }
  expect(real).toEqual([]);
}

export async function expectNoSideScroll(page: Page) {
  const tooWide = await page.evaluate(() => {
    const { scrollWidth, clientWidth } = document.documentElement;
    if (scrollWidth <= clientWidth) return [];
    return [...document.querySelectorAll("body *")]
      .filter((e) => e.getBoundingClientRect().right > clientWidth)
      .map((e) => `${e.tagName} ${e.className} "${e.textContent.slice(0, 40)}"`);
  });
  expect(tooWide).toEqual([]);
}

/**
 * Examines emails that several rules match, without the upload page. Tests run at the same time on
 * one database, so the returned text is in the subject of each email and in no other one.
 */
export async function examineMany(page: Page, count: number, atOnce = 4) {
  const id = randomUUID().slice(0, 8);
  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const headers = {
    "X-CSRF-Token": me.csrf_token,
    "Content-Type": "application/octet-stream",
    Origin: new URL(page.url()).origin,
  };
  const list = `/api/v1/analyses?q=${id}`;
  const done = (n: number) =>
    expect.poll(async () => (await (await page.request.get(list)).json()).total, { timeout: 60_000 }).toBe(n);
  for (let i = 1; i <= count; i++) {
    const sent = await page.request.post("/api/v1/analyses", { headers, data: suspicious(`${id} ${i}`) });
    expect(sent.status()).toBeLessThan(300);
    // In small groups, so that the emails of the other tests do not wait behind all of them.
    if (i % atOnce === 0 || i === count) await done(i);
  }
  return id;
}

/** Whether 3D works must not depend on the computer that runs the tests. */
export async function set3d(page: Page, works: boolean) {
  await page.addInitScript((works) => {
    const original = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, kind: string, options?: object) {
      if (!works) return null;
      // Test browsers may draw 3D in software, which the app refuses by itself.
      return original.call(this, kind, { ...options, failIfMajorPerformanceCaveat: false });
    } as typeof original;
  }, works);
}

export const suspicious = (id: string) =>
  Buffer.from(
    [
      "From: IT Service <notice@mailbox-service.test>", "To: sam@example.com",
      "Reply-To: help@freemail.test", `Subject: Password expires today ${id}`, "Content-Type: text/plain", "",
      `Your password will stop working in 24 hours. Confirm your account: http://login.test/${id.replace(" ", "-")}`,
    ].join("\r\n"),
  );
