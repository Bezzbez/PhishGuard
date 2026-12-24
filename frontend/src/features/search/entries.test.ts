import type { AnalysisItem, CaseItem } from "../../lib/api";
import { around, isSearchable, sectionsOf, summaryOf } from "./entries";

const email = { id: "e1", subject: "Password expires" } as AnalysisItem;
const found = { id: "c1", title: "Fake sign-in" } as CaseItem;
const none = { items: [], total: 0 };

it("waits for two letters, but one digit can be a case", () => {
  expect(["", "a", "7", "ab"].map(isSearchable)).toEqual([false, false, true, true]);
});

describe("the sections", () => {
  it("list cases, emails and pages, with the way to the rest", () => {
    const sections = sectionsOf("a&b", "analyst", { items: [email], total: 1200 }, { items: [found], total: 1 });
    expect(sections.map((s) => s.title)).toEqual(["Cases", "Emails"]);
    expect(sections[0]?.entries.map((e) => e.to)).toEqual(["/cases/c1"]);
    expect(sections[1]?.entries.map((e) => e.to)).toEqual(["/analyses/e1", "/history?q=a%26b"]);
    expect(sections[1]?.entries[1]).toMatchObject({ text: "All 1,200 in History" });
  });
  it("offer only the pages of the role", () => {
    const pages = (role: "viewer" | "analyst" | "administrator") =>
      sectionsOf("", role, none, none).flatMap((s) => s.entries.map((e) => e.to));
    expect(pages("viewer")).toEqual(["/cases", "/history", "/rules", "/quality"]);
    expect(pages("analyst")).not.toContain("/audit");
    expect(pages("administrator")).toContain("/audit");
  });
});

it("says what was found", () => {
  expect(summaryOf({ items: [], total: 1 }, none)).toBe("1 email and 0 cases found.");
});

it("marks the place that matches", () => {
  expect(around("Your Password expires", "password")).toEqual(["Your ", "Password", " expires"]);
  expect(around("Invoice", "bank")).toEqual(["Invoice", "", ""]);
  // This letter becomes two in lower case.
  expect(around("\u0130 password", "password")).toEqual(["\u0130 password", "", ""]);
});
