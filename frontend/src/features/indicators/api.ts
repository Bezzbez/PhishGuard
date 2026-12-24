import { request, send } from "../../lib/api";
import type { components } from "../../lib/api-types";

type Schemas = components["schemas"];
export type Indicator = Schemas["IndicatorItem"];
export type IndicatorDetails = Schemas["IndicatorOut"];
export type IndicatorKind = Schemas["IndicatorKind"];
export type Classification = Schemas["Classification"];
export type TrustedDomain = Schemas["TrustedDomain"];

export async function fetchIndicators(query: string): Promise<Schemas["IndicatorPage"]> {
  return (await (await request(`/indicators?${query}`)).json()) as Schemas["IndicatorPage"];
}

export async function fetchIndicator(id: string): Promise<IndicatorDetails> {
  return (await (await request(`/indicators/${encodeURIComponent(id)}`)).json()) as IndicatorDetails;
}

export async function classifyIndicator(id: string, body: Schemas["Classify"]): Promise<void> {
  await send("PATCH", `/indicators/${id}`, body);
}

export async function fetchSeenElsewhere(analysisId: string): Promise<Schemas["SeenElsewhere"]> {
  const path = `/analyses/${encodeURIComponent(analysisId)}/indicators`;
  return (await (await request(path)).json()) as Schemas["SeenElsewhere"];
}

export const indicatorExportUrl = (query: string) => `/api/v1/exports/indicators?${query}`;

export async function fetchAllowlist(query: string): Promise<Schemas["AllowlistPage"]> {
  return (await (await request(`/allowlist?${query}`)).json()) as Schemas["AllowlistPage"];
}

export async function trustDomain(body: Schemas["NewTrust"]): Promise<void> {
  await send("POST", "/allowlist", body);
}

export async function stopTrusting(id: string): Promise<void> {
  await send("DELETE", `/allowlist/${id}`);
}
