import { request } from "../../lib/api";
import type { components } from "../../lib/api-types";

type Schemas = components["schemas"];
export type Stats = Schemas["StatsOut"];
export type ChartColumn = Schemas["ChartColumn"];
export type ChartEmail = Schemas["ChartEmail"];
export type RuleEmails = Schemas["RuleEmails"];
export type Status = Schemas["StatusOut"];

export async function fetchStats(query: string): Promise<Stats> {
  return (await (await request(`/stats?${query}`)).json()) as Stats;
}

export async function fetchStatus(): Promise<Status> {
  return (await (await request("/status")).json()) as Status;
}

export const statsExportUrl = (query: string) => `/api/v1/exports/stats?${query}`;
