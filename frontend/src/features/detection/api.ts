import { request } from "../../lib/api";
import type { components } from "../../lib/api-types";

type Schemas = components["schemas"];
export type Rules = Schemas["RulesOut"];
export type Rule = Schemas["RuleOut"];
export type Quality = Schemas["QualityOut"];
export type QualityTest = Schemas["QualityTest"];
export type Measured = Schemas["Measured"];
export type Requirement = Schemas["Requirement"];

export async function fetchRules(): Promise<Rules> {
  return (await (await request("/rules")).json()) as Rules;
}

export async function fetchQuality(): Promise<Quality> {
  return (await (await request("/quality")).json()) as Quality;
}
