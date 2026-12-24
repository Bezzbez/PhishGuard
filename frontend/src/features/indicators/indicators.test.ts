import { expect, test } from "vitest";
import { daysLeft, endsIn, expiryDays, indicatorLink, indicatorQuery, withOpen } from "./indicators";

test("the page address becomes the API query, without the opened row", () => {
  const params = new URLSearchParams("q=a%26b&kind=url&kind=file&repeated=true&open=1&page=2");
  expect(indicatorQuery(params)).toBe(
    "q=a%26b&kind=url&kind=file&repeated=true&sort=last_seen&offset=25&limit=25",
  );
});

test("opening a row keeps the filters and the page", () => {
  const params = new URLSearchParams("q=a&page=3");
  expect(withOpen(params, "7").toString()).toBe("q=a&page=3&open=7");
  expect(withOpen(withOpen(params, "7"), null).toString()).toBe("q=a&page=3");
});

test("a link to an indicator survives special characters and long values", () => {
  const url = indicatorLink({ id: "7", value: `hxxps://a[.]test/?x=1&y#${"z".repeat(900)}` });
  const params = new URLSearchParams(url.split("?").slice(1).join("?"));
  expect(params.get("q")).toMatch(/^hxxps:\/\/a\[\.\]test\/\?x=1&y#z+$/);
  expect(params.get("q")).toHaveLength(400);
  expect(params.get("open")).toBe("7");
});

test("trust ends after today and within a year", () => {
  expect(expiryDays(new Date("2026-12-23T23:30:00Z"))).toEqual({
    first: "2026-12-24",
    last: "2027-12-23",
    suggested: "2027-03-23",
  });
});

test("the time left never says that ended trust still works", () => {
  const now = new Date("2026-12-23T22:00:00Z");
  expect(daysLeft("2026-12-23T00:00:00Z", now)).toBeNull();
  expect(daysLeft("2026-12-23T22:00:00Z", now)).toBeNull();
  expect(endsIn(daysLeft("2026-12-24T00:00:00Z", now) ?? -1)).toBe("ends today");
  expect(endsIn(daysLeft("2026-12-25T00:00:00Z", now) ?? -1)).toBe("1 day left");
  expect(endsIn(daysLeft("2027-01-02T00:00:00Z", now) ?? -1)).toBe("9 days left");
});
