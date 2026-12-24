import { expect, test } from "vitest";
import { filterQuery, listQuery, pageOf, withFilter } from "./filters";

test("the page address becomes the API query", () => {
  const params = new URLSearchParams("q=a%26b&risk=LOW&risk=HIGH&first_day=&other=1&page=3");
  expect(filterQuery(params).toString()).toBe("q=a%26b&risk=LOW&risk=HIGH");
  expect(listQuery(params)).toBe("q=a%26b&risk=LOW&risk=HIGH&sort=newest&offset=50&limit=25");
});

test("a broken page number means the first page", () => {
  for (const page of ["", "0", "-2", "x", "1.5"]) {
    expect(pageOf(new URLSearchParams({ page }))).toBe(1);
  }
});

test("changing a filter starts at the first page and keeps the others", () => {
  const next = withFilter(new URLSearchParams("q=a&risk=LOW&page=4"), "risk", ["HIGH", "LOW"]);
  expect(next.toString()).toBe("q=a&risk=HIGH&risk=LOW");
  expect(withFilter(next, "risk", []).toString()).toBe("q=a");
});
