import { filterQuery, paged } from "../history/filters";
import type { Classification, Indicator, IndicatorKind } from "./api";

export const KINDS: readonly { id: IndicatorKind; label: string }[] = [
  { id: "domain", label: "Domain or IP" },
  { id: "url", label: "Link" },
  { id: "sender", label: "Sender" },
  { id: "file", label: "File" },
];

export const CLASSES: readonly { id: Classification; label: string; hint: string }[] = [
  { id: "malicious", label: "Malicious", hint: "it is part of an attack" },
  { id: "suspicious", label: "Suspicious", hint: "it looks wrong, but is not proven" },
  { id: "benign", label: "Benign", hint: "it is known and harmless" },
  { id: "unknown", label: "Unknown", hint: "nobody can say yet" },
];

export const kindLabel = (kind: IndicatorKind) => KINDS.find((k) => k.id === kind)?.label ?? kind;

export const classOf = (id: Classification) =>
  CLASSES.find((c) => c.id === id) ?? { id, label: id, hint: "" };

export const emailCount = (count: number) => (count === 1 ? "1 email" : `${count.toLocaleString("en")} emails`);

/** The filters in the page address, as the API and the export expect them. */
export function indicatorFilters(params: URLSearchParams): URLSearchParams {
  const query = filterQuery(params, ["q", "kind", "classification", "repeated"]);
  query.set("sort", params.get("sort") || "last_seen");
  return query;
}

export const indicatorQuery = (params: URLSearchParams) => paged(indicatorFilters(params), params);

/** Open one row of the list, or close it. The filters and the page stay as they are. */
export function withOpen(params: URLSearchParams, id: string | null): URLSearchParams {
  const next = new URLSearchParams(params);
  if (id) next.set("open", id);
  else next.delete("open");
  return next;
}

/** The address of the list that shows this one indicator, opened. */
export function indicatorLink({ id, value }: Pick<Indicator, "id" | "value">): string {
  // The API accepts at most 500 characters. The start of a long link is enough to find it.
  return `/indicators?${new URLSearchParams({ q: value.slice(0, 400), open: id })}`;
}

const iso = (day: Date) => day.toISOString().slice(0, 10);

/** The days between which trust may expire, in UTC like the server, and a sensible start. */
export function expiryDays(now: Date): { first: string; last: string; suggested: string } {
  const shifted = (days: number) => iso(new Date(now.getTime() + days * 86_400_000));
  return { first: shifted(1), last: shifted(365), suggested: shifted(90) };
}

/** Whole days until trust ends at midnight UTC. Null once it has ended. */
export function daysLeft(expiresAt: string, now: Date): number | null {
  const left = Date.parse(expiresAt) - now.getTime();
  return left <= 0 ? null : Math.floor(left / 86_400_000);
}

export function endsIn(days: number): string {
  if (days === 0) return "ends today";
  return days === 1 ? "1 day left" : `${days} days left`;
}
