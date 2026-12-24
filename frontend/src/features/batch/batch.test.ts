import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { AnalysisItem, RiskClass } from "../../lib/api";
import type { BatchLine } from "./api";
import { problemWith, resultsOf } from "./batch";
import { retryUploads, startUploads, uploadsOf } from "./uploads";

function line(position: number, id: string, risk_class: RiskClass, score: number): BatchLine {
  const analysis: AnalysisItem = {
    id, risk_class, score, name: id, subject: "", sender: "", created_at: "", decision: null, submitted_by: "",
  };
  return { position, name: `${position}.eml`, state: "done", error: null, analysis };
}

test("the most dangerous email comes first, and unknown comes before low", () => {
  const results = resultsOf([
    line(0, "low", "LOW", 20),
    line(1, "unknown", "INSUFFICIENT_EVIDENCE", 0),
    line(2, "high", "HIGH", 60),
    { ...line(3, "", "LOW", 0), state: "failed", analysis: null },
    line(4, "higher", "HIGH", 70),
    line(5, "high", "HIGH", 60),
  ]);
  expect(results.map((r) => r.analysis.id)).toEqual(["higher", "high", "unknown", "low"]);
  expect(results[1]?.names).toEqual(["2.eml", "5.eml"]);
});

test("files that do not belong together are refused with a reason", () => {
  const files = (...names: string[]) => names.map((name) => ({ name }));
  expect(problemWith(files("a.eml", "b.msg"))).toBeNull();
  expect(problemWith(files("list.CSV"))).toBeNull();
  expect(problemWith(files("a.eml", "list.csv"))).toContain("alone");
  expect(problemWith(files(...Array<string>(101).fill("a.eml")))).toContain("You chose 101.");
});

const answer = (status: number) =>
  new Response(JSON.stringify({ message: `Error ${status}.` }), { status });
const fetching = vi.fn<typeof fetch>();
const position = (call: number) =>
  new URL(String(fetching.mock.calls[call]?.[0]), "http://x").searchParams.get("position");
const files = (count: number) => Array.from({ length: count }, () => new Blob(["x"]));

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("fetch", fetching);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  fetching.mockReset();
});

const leaving = () => {
  const event = new Event("beforeunload", { cancelable: true });
  window.dispatchEvent(event);
  return event.defaultPrevented;
};

test("at most three files travel at once, and leaving is confirmed until all arrived", async () => {
  const waiting: ((r: Response) => void)[] = [];
  fetching.mockImplementation(() => new Promise((resolve) => waiting.push(resolve)));
  startUploads("a", files(5));
  await vi.advanceTimersByTimeAsync(0);
  expect(fetching).toHaveBeenCalledTimes(3);
  expect(uploadsOf("a").pending.size).toBe(5);
  expect(leaving()).toBe(true);
  for (let i = 0; i < 5; i++) {
    waiting[i]?.(answer(202));
    await vi.advanceTimersByTimeAsync(0);
  }
  expect(fetching).toHaveBeenCalledTimes(5);
  expect(uploadsOf("a").pending.size).toBe(0);
  expect(leaving()).toBe(false);
});

test("a full queue is waited for, and other failures can be sent again", async () => {
  fetching
    .mockResolvedValueOnce(answer(429))
    .mockResolvedValueOnce(answer(500))
    // Too large: the server noted it, so sending it again is pointless.
    .mockResolvedValueOnce(answer(413))
    .mockImplementation(() => Promise.resolve(answer(202)));
  startUploads("b", files(3));
  await vi.advanceTimersByTimeAsync(100);
  expect([...uploadsOf("b").pending]).toEqual([0]);
  expect([...uploadsOf("b").failed]).toEqual([[1, "Error 500."]]);
  await vi.advanceTimersByTimeAsync(5000);
  expect(position(3)).toBe("0");
  expect(uploadsOf("b").pending.size).toBe(0);
  retryUploads("b");
  await vi.advanceTimersByTimeAsync(0);
  expect(position(4)).toBe("1");
  expect(uploadsOf("b").failed.size).toBe(0);
  retryUploads("b");
  expect(fetching).toHaveBeenCalledTimes(5);
});
