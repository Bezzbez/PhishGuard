import { type Browser, type Page, expect, test } from "@playwright/test";
import { expectAccessible, expectNoSideScroll, goTo, signIn } from "./helpers";

const unique = () => `Alert ${crypto.randomUUID()}`;

async function examine(page: Page, subject: string) {
  await page.goto("/");
  await page.locator('input[type="file"]').setInputFiles({
    name: "note.eml",
    mimeType: "message/rfc822",
    buffer: Buffer.from(
      `From: Ann <ann@example.com>\r\nTo: sam@example.org\r\nSubject: ${subject}\r\n\r\nHello.\r\n`,
    ),
  });
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Risk: /);
}

async function asViewer(browser: Browser): Promise<Page> {
  const page = await (await browser.newContext()).newPage();
  await signIn(page, "viewer");
  return page;
}

test("an analyst takes an email from verdict to closed case, and a viewer reads it", async ({
  page,
  browser,
}) => {
  await signIn(page, "analyst");
  const subject = unique();
  await examine(page, subject);
  const email = page.url();

  await page.getByRole("link", { name: "Record your decision" }).click();
  await page.getByRole("radio", { name: /^Phishing/ }).check();
  await page.getByLabel("Why?").fill("The bank confirmed it is fake.");
  await page.getByRole("button", { name: "Save the verdict" }).click();
  await expect(page.getByRole("list", { name: "Verdicts of analysts" })).toContainText("The bank confirmed");
  await expect(page.getByLabel("Why?")).toHaveValue("");
  await expectAccessible(page);
  await expectNoSideScroll(page);

  await page.getByRole("button", { name: "Start a new case with this email" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(subject);
  const address = page.url();
  await expect(page.getByRole("heading", { name: "1 email" })).toBeVisible();
  // Browsing the list with the keyboard gives the case to nobody. Only the button does.
  const changes: string[] = [];
  page.on("request", (r) => r.method() === "PATCH" && changes.push(r.url()));
  const assignee = page.getByRole("combobox", { name: "Assigned to" });
  await assignee.press("ArrowDown");
  await expect(assignee).not.toHaveValue("");
  expect(changes).toEqual([]);
  await assignee.selectOption({ label: "Test analyst" });
  await page.getByRole("button", { name: "Assign to Test analyst" }).click();
  await expect(page.getByText("assigned the case to Test analyst")).toBeVisible();
  await expect(assignee).toBeFocused();
  await expect(page.getByRole("button", { name: /^Assign to/ })).toHaveCount(0);
  await page.getByLabel("Add a note").fill("<b>Two people clicked.</b>");
  await page.getByRole("button", { name: "Add the note" }).click();
  await expect(page.getByRole("region", { name: "Notes" })).toContainText("<b>Two people clicked.</b>");

  const viewer = await asViewer(browser);
  await viewer.goto(address);
  await expect(viewer.getByRole("heading", { level: 1 })).toHaveText("This case cannot be shown.");
  await page.getByLabel("Viewer to share with").selectOption({ label: "Test viewer" });
  await page.getByRole("button", { name: "Share", exact: true }).click();
  await expect(page.getByRole("button", { name: "Stop sharing with Test viewer" })).toBeVisible();
  await expectAccessible(page);
  await expectNoSideScroll(page);

  await viewer.goto(`/cases?q=${encodeURIComponent(subject)}`);
  await viewer.getByRole("link", { name: subject }).click();
  await expect(viewer.getByText("<b>Two people clicked.</b>")).toBeVisible();
  // Viewers change nothing, but they may download the report.
  await expect(viewer.getByRole("main").getByRole("button")).toHaveText(["Report"]);
  await expectAccessible(viewer);
  await viewer.getByRole("link", { name: subject }).click();
  await viewer.getByRole("link", { name: "Open the result" }).click();
  await expect(viewer.getByText("The bank confirmed it is fake.")).toBeVisible();
  await expect(viewer.getByRole("button", { name: "Save the verdict" })).toHaveCount(0);
  await expectAccessible(viewer);
  await expectNoSideScroll(viewer);

  for (const move of ["Start the review", "Mark as reviewed", "Close the case"]) {
    await page.getByRole("button", { name: move }).click();
  }
  await expect(page.getByRole("button", { name: "Reopen the case" })).toBeVisible();
  await expect(page.getByLabel("Add a note")).toHaveCount(0);
  await page.getByRole("button", { name: "Stop sharing with Test viewer" }).click();
  await expect(page.getByRole("button", { name: "Stop sharing with Test viewer" })).toHaveCount(0);
  await viewer.goto(email);
  await expect(viewer.getByRole("heading", { level: 1 })).toHaveText("This analysis cannot be shown.");
  await viewer.context().close();
});

test("an email can join an existing case, be removed, and the title can change", async ({ page }) => {
  await signIn(page, "analyst");
  const title = unique();
  await goTo(page, "Cases");
  await page.getByLabel("Title", { exact: true }).fill(title);
  await page.getByRole("button", { name: "Open the case" }).click();
  await expect(page.getByText("To add one, open an examined email")).toBeVisible();

  const subject = unique();
  await examine(page, subject);
  const choice = page.getByLabel("Open case to add this email to");
  const option = choice.locator("option", { hasText: title });
  await choice.selectOption((await option.getAttribute("value")) ?? "");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await page.getByRole("region", { name: "Cases" }).getByRole("link", { name: title }).click();
  await page.getByRole("button", { name: `Remove “${subject}” from the case` }).click();
  await expect(page.getByRole("heading", { name: "0 emails" })).toBeVisible();

  await page.getByRole("button", { name: "Change the title" }).click();
  await page.getByLabel("Title of the case").fill(`${title} renamed`);
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(`${title} renamed`);

  await page.goto(`/cases?q=${encodeURIComponent(title)}`);
  await expect(page.getByRole("list", { name: "Cases" }).getByRole("listitem")).toHaveCount(1);
  await expectAccessible(page);
  await expectNoSideScroll(page);
  await page.getByRole("button", { name: "Closed" }).click();
  await expect(page.getByText("No case matches these filters.")).toBeVisible();
});

test("the disagreement report lists phishing that the rules missed", async ({ page }) => {
  await signIn(page, "analyst");
  const subject = unique();
  await examine(page, subject);
  await page.getByRole("radio", { name: /^Phishing/ }).check();
  await page.getByLabel("Why?").fill("Reported by three people.");
  await page.getByRole("button", { name: "Save the verdict" }).click();
  await expect(page.getByRole("list", { name: "Verdicts of analysts" })).toBeVisible();
  await goTo(page, "History");
  await page.getByRole("link", { name: "Where analysts disagreed" }).click();
  await expect(page.getByRole("link", { name: subject })).toBeVisible();
  await expectAccessible(page);
  await expectNoSideScroll(page);
  await page.getByRole("button", { name: "False alarms" }).click();
  await expect(page.getByRole("link", { name: subject })).toHaveCount(0);
});
