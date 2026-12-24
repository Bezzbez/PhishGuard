import { expect, test } from "vitest";
import type { Measured, Rule } from "./api";
import { chooseRules, compare, decisionWords, percent, rangeWords, viewOf } from "./detection";

const rule = (id: string, category: Rule["category"], weight: number, use: Partial<NonNullable<Rule["use"]>> | null = {}) =>
  ({
    id, category, weight, title: `Title ${id}`, description: "Goes to another domain", action: "", innocent: [], severity: "low",
    use: use && { emails: 0, judged: 0, unsure: 0, missed: 0, false_alarms: 0, ...use },
  }) as Rule;
const RULES = [
  rule("words", "content", 10, { emails: 9, judged: 4, missed: 1 }),
  rule("reply", "sender", 5, { emails: 2, judged: 2, false_alarms: 2 }),
  rule("brand", "sender", 30),
];
const ids = (query: string, counted = true) =>
  chooseRules(RULES, viewOf(new URLSearchParams(query), counted)).map((r) => r.id);
const measured = (flagged: number, emails: number, interval: [number, number]): Measured => ({ name: "", flagged, emails, interval });

test("rules are searched, filtered and sorted from the address", () => {
  expect(ids("")).toEqual(["brand", "reply", "words"]);
  expect(ids("sort=matched")).toEqual(["words", "reply", "brand"]);
  expect(ids("sort=disagreed")).toEqual(["reply", "words", "brand"]);
  expect(ids("q=DOMAIN+brand")).toEqual(["brand"]);
  expect(ids("q=wording")).toEqual(["words"]);
  expect(ids("category=content&category=nonsense")).toEqual(["words"]);
  expect(ids("sort=nonsense")).toEqual(ids(""));
});

test("a viewer cannot sort by counts that they do not get", () => {
  expect(viewOf(new URLSearchParams("sort=matched"), false).sort).toBe("category");
  expect(viewOf(new URLSearchParams("sort=points"), false).sort).toBe("points");
});

test("the words about decisions never judge the rule", () => {
  expect(decisionWords(rule("a", "urls", 1, null))).toBe("");
  expect(decisionWords(rule("a", "urls", 1, { emails: 3 }))).toBe("No person has decided about these emails yet.");
  expect(decisionWords(rule("a", "urls", 1, { emails: 3, judged: 1 }))).toBe(
    "People decided about 1 email and agreed with every rating.",
  );
  const text = decisionWords(rule("a", "urls", 1, { emails: 9, judged: 6, false_alarms: 2, missed: 1, unsure: 1 }));
  expect(text).toBe(
    "People decided about 6 emails: 2 rated High or Critical, but the person said harmless or spam; " +
      "1 rated lower, but the person said phishing; 1 where the person was not sure.",
  );
});

test("small shares are not rounded to nothing", () => {
  expect([0, 0.0004, 0.108, 0.02, 0.9995, 1].map(percent)).toEqual(["0%", "under 0.1%", "10.8%", "2%", "over 99.9%", "100%"]);
  expect(rangeWords(measured(0, 335, [0, 0.011]))).toBe("0% to 1.1%");
});

test("a target counts as met only when the whole range meets it", () => {
  expect(compare(measured(142, 1317, [0.092, 0.126]), 0.85, true)).toBe("missed");
  expect(compare(measured(0, 335, [0, 0.011]), 0.02, false)).toBe("met");
  expect(compare(measured(2, 69, [0.004, 0.101]), 0.02, false)).toBe("unclear");
  expect(compare(measured(9, 10, [0.55, 0.99]), 0.85, true)).toBe("unclear");
});
