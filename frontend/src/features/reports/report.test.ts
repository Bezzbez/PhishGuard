import { expect, test } from "vitest";
import { count, findingWords } from "./report";

test("counts read like words", () => {
  expect([0, 1, 2, 1200].map((n) => count(n, "email"))).toEqual(["No emails", "1 email", "2 emails", "1,200 emails"]);
});

test("a preview names a few findings and counts the rest", () => {
  expect(findingWords([])).toBe("No findings");
  expect(findingWords(["A"])).toBe("1 finding: A");
  expect(findingWords(["A", "B", "C", "D", "E"])).toBe("5 findings: A, B, C and 2 more");
});
