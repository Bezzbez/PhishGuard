import { describe, expect, it } from "vitest";
import {
  ago,
  changeOf,
  chosenPeriod,
  columnName,
  historyLink,
  labelled,
  linesOf,
  periodBefore,
  periodQuery,
  periodWords,
  scale,
  shareChange,
} from "./dashboard";

const NOW = Date.parse("2026-12-23T23:30:00Z");
const period = (query: string) => chosenPeriod(new URLSearchParams(query), NOW);
const column = (first_day: string, last_day: string) => ({ first_day, last_day, counts: {} as never });

describe("the period", () => {
  it("covers 30 days until today by default", () => {
    expect(period("")).toEqual({ first: "2026-11-24", last: "2026-12-23", preset: 30 });
    expect(period("days=7").first).toBe("2026-12-17");
  });
  it("ignores presets that do not exist", () => {
    expect(period("days=-1").preset).toBe(30);
  });
  it("takes a chosen period, also with one end only", () => {
    expect(period("first_day=2026-01-01")).toEqual({ first: "2026-01-01", last: "2026-12-23", preset: null });
    expect(period("last_day=2026-01-30").first).toBe("2026-01-01");
    expect(periodQuery(period("days=7"))).toBe("first_day=2026-12-17&last_day=2026-12-23");
  });
});

describe("the period before", () => {
  it("is as long and ends the day before", () => {
    expect(periodBefore(period("days=7"))).toEqual({ first: "2026-12-10", last: "2026-12-16", preset: null });
    expect(periodBefore(period("first_day=2026-12-23&last_day=2026-12-23"))?.first).toBe("2026-12-22");
  });
  it("does not exist when the days are the wrong way round", () => {
    expect(periodBefore(period("first_day=2026-12-23&last_day=2026-12-01"))).toBeNull();
  });
  it("is compared in words", () => {
    expect(changeOf(12, 9, 30)).toBe("3 more than the 30 days before");
    expect(changeOf(9, 1200, 7)).toBe("1,191 fewer than the 7 days before");
    expect(changeOf(4, 4, 1)).toBe("The same as the day before");
    expect(changeOf(4, 0, 7)).toBe("None in the 7 days before");
  });
  it("compares shares only when there are enough emails", () => {
    expect(shareChange({ HIGH: 10, LOW: 10 }, { HIGH: 5, LOW: 15 })).toBe("Up from 25% before");
    expect(shareChange({ HIGH: 5, LOW: 15 }, { CRITICAL: 5, LOW: 15 })).toBe("Also 25% before");
    expect(shareChange({ HIGH: 1 }, { LOW: 40 })).toBeNull();
  });
});

it("ignores days in the address that do not exist", () => {
  expect(period("last_day=nonsense").preset).toBe(30);
  expect(period("first_day=2026-99-99").preset).toBe(30);
});

it("says how long ago something was", () => {
  expect(ago("2026-12-23T23:29:40Z", NOW)).toBe("just now");
  expect(ago("2026-12-23T23:25:00Z", NOW)).toBe("5 min ago");
  expect(ago("2026-12-23T20:00:00Z", NOW)).toBe("3 h ago");
  expect(ago("2026-12-01T20:00:00Z", NOW)).toContain("2026");
  // The clocks of the server and the browser differ a little.
  expect(ago("2026-12-23T23:30:30Z", NOW)).toBe("just now");
});

describe("the scale", () => {
  it.each([
    [0, 1], [1, 1], [3, 3], [7, 8], [12, 20], [24, 30], [41, 50], [100, 100], [101, 200], [999, 1000],
  ])("for %i ends at %i", (largest, top) => {
    expect(scale(largest).top).toBe(top);
  });
  it("has only whole numbers", () => {
    for (let n = 0; n < 300; n++) {
      const { top, ticks } = scale(n);
      expect(top).toBeGreaterThanOrEqual(n);
      expect(ticks.every(Number.isInteger)).toBe(true);
    }
  });
});

describe("names", () => {
  it("says which days a column covers", () => {
    expect(columnName(column("2026-12-23", "2026-12-23"), "day")).toBe("23 Dec 2026");
    expect(columnName(column("2026-12-07", "2026-12-13"), "week")).toBe("7 Dec to 13 Dec 2026");
    expect(columnName(column("2026-02-01", "2026-02-28"), "month")).toBe("Feb 2026");
    // A month that the period cuts must not look like a whole one.
    expect(columnName(column("2026-12-01", "2026-12-23"), "month")).toBe("1 Dec to 23 Dec 2026");
  });
  it("labels the last column and others with even gaps", () => {
    expect(labelled(3, 6)).toEqual([0, 1, 2]);
    expect(labelled(14, 7)).toEqual([1, 3, 5, 7, 9, 11, 13]);
    expect(labelled(31, 3)).toEqual([8, 19, 30]);
  });
});

it("links to the same emails in the history", () => {
  expect(historyLink("2026-12-01", "2026-12-02", ["HIGH", "CRITICAL"])).toBe(
    "/history?first_day=2026-12-01&last_day=2026-12-02&risk=HIGH&risk=CRITICAL",
  );
});

it("names the period in a sentence", () => {
  expect(periodWords(period("days=7"))).toBe("in the last 7 days");
  expect(periodWords(period("days=365"))).toBe("in the last year");
  expect(periodWords(period("first_day=2026-12-01&last_day=2026-12-05"))).toBe("from 1 Dec 2026 to 5 Dec 2026");
  expect(periodWords(period("first_day=2026-12-01&last_day=2026-12-01"))).toBe("on 1 Dec 2026");
});

describe("single lines in the chart", () => {
  const days = ["2026-12-21", "2026-12-22", "2026-12-23"];
  const columns = days.map((d, i) => ({ first_day: d, last_day: d, counts: { LOW: i } as never }));
  const emails = ["2026-12-22", "2026-12-23", "2026-12-23"].map((day, i) => ({
    id: String(i), day, risk_class: "LOW" as const, score: 5, decided: false,
  }));
  it("stand side by side around the middle of their day", () => {
    const lines = linesOf(emails, columns, 300);
    expect(lines?.map((l) => [l.column, l.shift])).toEqual([[1, 0], [2, -2], [2, 2]]);
  });
  it("move closer together before they give way to bars", () => {
    expect(linesOf(emails, columns, 3 * 7)?.map((l) => l.shift)).toEqual([0, -1.5, 1.5]);
    expect(linesOf(emails, columns, 3 * 5)).toBeNull();
  });
  it("are not drawn when the server says there are too many", () => {
    expect(linesOf(null, columns, 10_000)).toBeNull();
  });
});
