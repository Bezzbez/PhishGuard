import { CATEGORY_NAMES } from "../analysis/evidence";
import type { Measured, Rule } from "./api";

export type Category = Rule["category"];
export const CATEGORIES = Object.keys(CATEGORY_NAMES) as Category[];

export const SORTS = [
  { id: "category", label: "By category" },
  { id: "points", label: "Most points" },
  { id: "matched", label: "Matched most" },
  { id: "disagreed", label: "Disagreed most" },
] as const;
export type Sort = (typeof SORTS)[number]["id"];

export const disagreed = (rule: Rule) => (rule.use ? rule.use.missed + rule.use.false_alarms : 0);

export interface RuleView {
  text: string;
  categories: Category[];
  sort: Sort;
}

/** The address can hold anything that somebody typed. */
export function viewOf(params: URLSearchParams, counted: boolean): RuleView {
  const sort = SORTS.find((s) => s.id === params.get("sort"))?.id ?? "category";
  return {
    text: params.get("q") ?? "",
    categories: CATEGORIES.filter((c) => params.getAll("category").includes(c)),
    sort: counted || sort === "points" ? sort : "category",
  };
}

/** Every word must appear somewhere in what the page says about the rule. */
export function chooseRules(rules: readonly Rule[], { text, categories, sort }: RuleView): Rule[] {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean);
  const found = rules.filter((rule) => {
    if (categories.length > 0 && !categories.includes(rule.category)) return false;
    const all = [rule.title, rule.description, rule.id, CATEGORY_NAMES[rule.category]].join(" ").toLowerCase();
    return words.every((word) => all.includes(word));
  });
  const value = {
    category: () => 0,
    points: (r: Rule) => r.weight,
    matched: (r: Rule) => r.use?.emails ?? 0,
    disagreed,
  }[sort];
  return found.sort(
    (a, b) =>
      (sort === "category" ? CATEGORIES.indexOf(a.category) - CATEGORIES.indexOf(b.category) : 0) ||
      value(b) - value(a) ||
      b.weight - a.weight ||
      a.title.localeCompare(b.title),
  );
}

const number = (n: number) => n.toLocaleString("en");
const emails = (n: number) => `${number(n)} ${n === 1 ? "email" : "emails"}`;

/** What people decided about the emails of a rule. It never says that the rule was right or wrong. */
export function decisionWords(rule: Rule): string {
  if (!rule.use || rule.use.emails === 0) return "";
  const { judged, unsure, missed, false_alarms } = rule.use;
  if (judged === 0) return "No person has decided about these emails yet.";
  const parts = [
    false_alarms > 0 && `${number(false_alarms)} rated High or Critical, but the person said harmless or spam`,
    missed > 0 && `${number(missed)} rated lower, but the person said phishing`,
    unsure > 0 && `${number(unsure)} where the person was not sure`,
  ].filter(Boolean);
  const start = `People decided about ${emails(judged)}`;
  return parts.length > 0 ? `${start}: ${parts.join("; ")}.` : `${start} and agreed with every rating.`;
}

/** One decimal, except for whole numbers. Never rounds a few errors to none, or almost all to all. */
export function percent(share: number): string {
  const value = share * 100;
  if (value > 0 && value < 0.1) return "under 0.1%";
  if (value < 100 && value > 99.9) return "over 99.9%";
  return `${Number(value.toFixed(1))}%`;
}

export const shareOf = (m: Measured) => m.flagged / m.emails;
export const countWords = (m: Measured) => `${number(m.flagged)} of ${number(m.emails)}`;
export const rangeWords = ({ interval: [low, high] }: Measured) =>
  `${Number((low * 100).toFixed(1))}% to ${percent(high)}`;

/**
 * A target is met only when the whole range is on the right side of it. One good number from few
 * emails is not enough.
 */
export function compare(m: Measured, target: number, atLeast: boolean): "met" | "unclear" | "missed" {
  const [low, high] = m.interval;
  if (atLeast ? low >= target : high <= target) return "met";
  if (atLeast ? high < target : low > target) return "missed";
  return "unclear";
}
