import { QueryClient } from "@tanstack/react-query";
import { expect, test, vi } from "vitest";
import { startUploads, uploadsOf } from "../features/batch/uploads";
import { type Me, waitForResult } from "../lib/api";
import { problemText } from "../lib/leaving";
import { ME, setPerson } from "./session";

const person = (id: string, role: Me["role"] = "analyst") => ({ id, role }) as Me;

test("another person, or nobody, loses everything that was loaded", () => {
  const client = new QueryClient();
  setPerson(client, person("a"));
  client.setQueryData(["analysis", "1"], "private");
  // The same person again, for example after the page asked who is signed in.
  setPerson(client, person("a"));
  expect(client.getQueryData(["analysis", "1"])).toBe("private");
  setPerson(client, person("b"));
  expect(client.getQueryData(["analysis", "1"])).toBeUndefined();
  expect(client.getQueryData(ME)).toEqual(person("b"));
  client.setQueryData(["analysis", "2"], "private");
  setPerson(client, null);
  expect(client.getQueryCache().getAll().map((q) => q.queryKey)).toEqual([ME]);
});

test("files that still wait are not sent for the next person", async () => {
  const client = new QueryClient();
  setPerson(client, person("a"));
  const answers: (() => void)[] = [];
  const ask = vi.fn(
    () => new Promise((resolve) => answers.push(() => resolve(new Response("{}", { status: 202 })))),
  );
  vi.stubGlobal("fetch", ask);
  startUploads("batch", Array.from({ length: 6 }, () => new Blob(["x"])));
  expect(ask).toHaveBeenCalledTimes(3);
  setPerson(client, null);
  expect(uploadsOf("batch").pending.size).toBe(0);
  for (const answer of answers) answer();
  await new Promise((resolve) => setTimeout(resolve, 20));
  expect(ask).toHaveBeenCalledTimes(3);
  expect(uploadsOf("batch").pending.size).toBe(0);

  // The next person can upload as usual.
  startUploads("other", [new Blob(["y"])]);
  expect(ask).toHaveBeenCalledTimes(4);
  answers.at(-1)?.();
  await vi.waitFor(() => expect(uploadsOf("other").pending.size).toBe(0));
  vi.unstubAllGlobals();
});

test("nobody waits for a result after leaving, and that is no problem to report", async () => {
  const visit = new AbortController();
  const ask = vi.fn(() => {
    visit.abort();
    return Promise.resolve(new Response(JSON.stringify({ status: "done", analysis_id: "a" })));
  });
  vi.stubGlobal("fetch", ask);
  const waiting = waitForResult({ job_id: "j", analysis_id: null }, visit.signal);
  const error = await waiting.then(() => null, (e: Error) => e);
  expect(error?.name).toBe("AbortError");
  expect(problemText(error)).toBeNull();
  expect(problemText(new Error("Too large"))).toBe("Too large");
  expect(ask).toHaveBeenCalledTimes(1);
  vi.unstubAllGlobals();
});
