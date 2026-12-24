import type { RiskClass } from "../../lib/api";

export const PAGE_SIZE = 25;
export const RISKS: readonly RiskClass[] = [
  "CRITICAL",
  "HIGH",
  "MEDIUM",
  "LOW",
  "INSUFFICIENT_EVIDENCE",
];
const FILTERS = ["q", "risk", "first_day", "last_day", "mine"] as const;

/** The filters in the page address, without empty or unknown entries. */
export function filterQuery(
  params: URLSearchParams,
  keys: readonly string[] = FILTERS,
): URLSearchParams {
  const query = new URLSearchParams();
  for (const key of keys) {
    for (const value of params.getAll(key)) if (value) query.append(key, value);
  }
  return query;
}

export function pageOf(params: URLSearchParams): number {
  const page = Number(params.get("page"));
  return Number.isInteger(page) && page > 0 ? Math.min(page, 40_000) : 1;
}

/** Add the part of the list that this page shows. */
export function paged(query: URLSearchParams, params: URLSearchParams): string {
  query.set("offset", String((pageOf(params) - 1) * PAGE_SIZE));
  query.set("limit", String(PAGE_SIZE));
  return query.toString();
}

export function listQuery(params: URLSearchParams): string {
  const query = filterQuery(params);
  query.set("sort", params.get("sort") || "newest");
  return paged(query, params);
}

/** Change one filter. The page number starts over, because the list is a different one. */
export function withFilter(
  params: URLSearchParams,
  key: string,
  values: readonly string[],
): URLSearchParams {
  const next = new URLSearchParams(params);
  next.delete(key);
  next.delete("page");
  for (const value of values) if (value) next.append(key, value);
  return next;
}
