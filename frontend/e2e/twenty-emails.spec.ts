import { type Page, expect, test } from "@playwright/test";
import { examineMany, signIn } from "./helpers";

/**
 * The repeatable measurement of docs/design/REDESIGN.md: an analyst checks 20 emails from history.
 * For each one the verdict and the strongest finding must be on the screen, then comes the next.
 * It counts what the person does. It says nothing about how long a person needs.
 */
const EMAILS = 20;

async function counting(page: Page, work: () => Promise<void>) {
  await page.evaluate(() => {
    const seen = { clicks: 0, keys: 0, pages: 0 };
    Object.assign(window, { seen });
    let path = location.pathname;
    addEventListener("click", () => (seen.clicks += 1), true);
    addEventListener("keydown", () => (seen.keys += 1), true);
    const look = () => {
      if (location.pathname !== path) seen.pages += 1;
      path = location.pathname;
      requestAnimationFrame(look);
    };
    look();
  });
  await work();
  await page.waitForTimeout(100);
  return page.evaluate(() => (window as unknown as { seen: Record<string, number> }).seen);
}

test.describe("checking 20 emails from history", () => {
  test.beforeEach(async ({ page }, info) => {
    test.skip(info.project.name !== "desktop", "Defined for a desktop");
    await signIn(page, "analyst");
    await page.goto(`/history?q=${await examineMany(page, EMAILS)}`);
    await expect(page.getByRole("list", { name: "Analyses" }).getByRole("listitem")).toHaveCount(EMAILS);
  });

  test("by opening every result", async ({ page }, info) => {
    const rows = page.getByRole("list", { name: "Analyses" }).getByRole("link");
    const counts = await counting(page, async () => {
      for (let i = 0; i < EMAILS; i++) {
        // The first click shows the preview, the second one the result.
        await rows.nth(i).click();
        await expect(rows.nth(i)).toHaveAttribute("aria-current", "true");
        await rows.nth(i).click();
        await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Risk: /);
        await expect(page.getByRole("region", { name: "Findings" }).getByRole("heading", { level: 3 }).first()).toBeInViewport();
        // The button of the browser, which the page cannot count.
        if (i < EMAILS - 1) await page.goBack();
        if (i < EMAILS - 1) await expect(rows).toHaveCount(EMAILS);
      }
    });
    info.annotations.push({ type: "measured", description: JSON.stringify({ ...counts, back: EMAILS - 1 }) });
    console.log("Opening every result:", counts, "and the Back button", EMAILS - 1, "times");
  });

  test("with the preview beside the list", async ({ page }, info) => {
    const rows = page.getByRole("list", { name: "Analyses" }).getByRole("link");
    const preview = page.getByRole("complementary", { name: "Preview" });
    const counts = await counting(page, async () => {
      for (let i = 0; i < EMAILS; i++) {
        if (i === 0) await rows.first().click();
        else await page.keyboard.press("ArrowDown");
        await expect(preview.getByRole("heading", { name: `Preview, ${i + 1} of ${EMAILS} on this page` })).toBeVisible();
        await expect(preview.getByRole("region", { name: "Findings" }).getByRole("button").first()).toBeInViewport();
      }
    });
    info.annotations.push({ type: "measured", description: JSON.stringify({ ...counts, back: 0 }) });
    console.log("With the preview:", counts, "and the Back button 0 times");
    expect(counts.pages).toBe(0);
  });
});
