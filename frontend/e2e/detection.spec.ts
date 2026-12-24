import { type Page, expect, test } from "@playwright/test";
import { examineMany, expectAccessible, expectNoSideScroll, goTo, signIn } from "./helpers";

const rule = (page: Page, title: string) =>
  page.locator("main li").filter({ has: page.getByText(title, { exact: true }) });

test("an analyst reads what a rule means, how often it matched and what people decided", async ({ page }) => {
  await signIn(page, "analyst");
  const id = await examineMany(page, 1);
  const list = await (await page.request.get(`/api/v1/analyses?q=${id}`)).json();
  const { result } = await (await page.request.get(`/api/v1/analyses/${list.items[0].id}`)).json();
  const [{ rule_id, title }] = result.findings;
  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const sent = await page.request.post(`/api/v1/analyses/${list.items[0].id}/verdicts`, {
    headers: { "X-CSRF-Token": me.csrf_token, Origin: new URL(page.url()).origin },
    data: { kind: "legitimate", reason: "A test of our own" },
  });
  expect(sent.ok()).toBe(true);
  await goTo(page, "Rules");
  const { version, rules } = await (await page.request.get("/api/v1/rules")).json();
  await expect(page.getByText(`${rules.length} rules, version ${version}`)).toBeVisible();
  await expect(page.getByText("does not prove that a rule was wrong")).toBeVisible();

  await page.getByLabel("Find a rule").fill(rule_id);
  const row = rule(page, title);
  await expect(page.locator("main li details")).toHaveCount(1);
  await expect(row).toContainText(/Matched in [\d,]+ emails?/);
  await expect(row).toContainText(/[\d,]+ decided, /);
  await row.locator("summary").press("Enter");
  await expect(row.getByText(/^People decided about/)).toBeVisible();
  await expect(row.getByText(rule_id)).toBeVisible();
  await expectAccessible(page);
  await expectNoSideScroll(page);

  await page.reload();
  await expect(page.getByLabel("Find a rule")).toHaveValue(rule_id);
  // Letter by letter, also in the middle: the address must not overwrite what somebody types.
  await page.getByLabel("Find a rule").fill("");
  await page.getByLabel("Find a rule").pressSequentially("no rule");
  for (let i = 0; i < 4; i++) await page.keyboard.press("ArrowLeft");
  await page.keyboard.type("such ");
  await expect(page.getByLabel("Find a rule")).toHaveValue("no such rule");
  await expect(page.getByText("No rule matches these filters.")).toBeVisible();
});

test("rules are filtered and ordered, and the whole page is accessible", async ({ page }) => {
  await signIn(page, "analyst");
  await page.goto("/rules");
  await expect(page.getByRole("region", { name: "Sender" })).toBeVisible();
  await expectAccessible(page);
  await expectNoSideScroll(page);
  await page.getByRole("button", { name: "Links" }).click();
  await expect(page.getByRole("region", { name: "Sender" })).toHaveCount(0);
  await page.getByLabel("Order").selectOption("Most points");
  await expect(page).toHaveURL(/category=urls&sort=points/);
  const points = await page.locator("main summary .font-mono").allInnerTexts();
  const weights = points.map((p) => Number.parseFloat(p));
  expect(weights.length).toBeGreaterThan(5);
  expect(weights).toEqual([...weights].sort((a, b) => b - a));
});

test("a viewer reads the rules, but not how often they matched", async ({ page }) => {
  await signIn(page, "viewer");
  await goTo(page, "Rules");
  await expect(rule(page, "Replies go to another domain")).toBeVisible();
  await expect(page.locator("main")).not.toContainText(/Matched in|No matches|decided/);
  await expect(page.getByLabel("Order").locator("option")).toHaveText(["By category", "Most points"]);
});

test("the measured quality is shown with its limits and the NO-GO", async ({ page }) => {
  await signIn(page, "viewer");
  await goTo(page, "Detection quality");
  const quality = await (await page.request.get("/api/v1/quality")).json();
  const [newest] = quality.tests;
  const headline = page.getByRole("region", { name: "Phishing that was flagged" }).first();
  await expect(headline).toContainText(`${newest.flagged} of ${newest.emails.toLocaleString("en")} emails`);
  await expect(headline).toContainText("Target missed.");
  await expect(page.getByRole("note")).toHaveCount(quality.current_measured ? 0 : 1);
  await expect(page.getByText("That is why Low never means safe.")).toBeVisible();
  await expect(page.getByRole("heading", { name: /NO-GO/ })).toBeVisible();
  for (const reason of quality.decision.reasons) await expect(page.getByText(reason.title)).toBeVisible();
  await expectAccessible(page);
  await expectNoSideScroll(page);
});
