import { expect, test } from "vitest";
import type { AuditEvent } from "../../lib/api";
import { KINDS, actionWords, actorWords, byDay, isRefusal, ofKinds } from "./audit";

const event = (action: string, at = "2026-12-23T12:00:00Z", actor_name: string | null = "Ann") =>
  ({ id: 1, at, action, actor_name, object_type: null, object_id: null, details: {} }) as AuditEvent;

test("entries are grouped by day and keep their order", () => {
  const events = [
    event("logout", "2026-12-23T12:30:00Z"),
    event("login.succeeded", "2026-12-23T12:00:00Z"),
    event("login.succeeded", "2026-12-20T12:00:00Z"),
  ];
  const days = byDay(events);
  expect(days.map((d) => d.events.length)).toEqual([2, 1]);
  expect(days.flatMap((d) => d.events)).toEqual(events);
  expect(byDay([])).toEqual([]);
});

test("a kind keeps only its entries, and an unknown one changes nothing", () => {
  const events = [event("login.failed"), event("logout"), event("user.created"), event("case.created")];
  expect(ofKinds(events, ["signing-in"])).toEqual(events.slice(0, 2));
  expect(ofKinds(events, ["users", "cases"])).toEqual(events.slice(2));
  expect(ofKinds(events, [])).toEqual(events);
  expect(ofKinds(events, ["nonsense"])).toEqual(events);
});

test("every kind finds something, and an action belongs to one kind only", () => {
  const actions = [
    "login.failed", "second_step.reset", "password.link_created", "settings.dkim_lookup_changed", "analysis.expired",
    "original.deleted", "batch.created", "case.shared", "allowlist.added", "indicator.exported", "stats.exported",
  ];
  for (const action of actions) {
    expect(KINDS.filter((k) => k.starts.some((s) => action.startsWith(s)))).toHaveLength(1);
    expect(actionWords(event(action))).not.toBe(action);
  }
});

test("the log says who acted, also when nobody was signed in", () => {
  expect(actorWords(event("logout"))).toBe("Ann");
  expect(actorWords(event("analysis.expired", undefined, null))).toBe("PhishGuard");
  expect(actorWords(event("login.failed", undefined, null))).toBe("Not signed in");
  expect(isRefusal(event("second_step.failed"))).toBe(true);
  expect(isRefusal(event("login.succeeded"))).toBe(false);
});
