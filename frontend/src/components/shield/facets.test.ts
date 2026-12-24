import { describe, expect, it } from "vitest";
import type { AnalysisResult } from "../../lib/api";
import { FACETS, SIDES, brightness, lightsOf, shade } from "./facets";

type Input = Pick<AnalysisResult, "checks" | "findings">;
const input = (states: Record<string, string>, findings: [string, string][]) =>
  ({
    checks: Object.entries(states).map(([category, state]) => ({ category, state, note: "" })),
    findings: findings.map(([category, severity]) => ({ category, severity })),
  }) as unknown as Input;

describe("the lights of the shield", () => {
  it("come from the checks when nothing was found", () => {
    const lights = lightsOf(input({ sender: "checked", urls: "partial", authentication: "not_checked" }, []));
    expect(lights).toEqual({
      sender: "plain", urls: "dim", authentication: "dark", content: "dark", attachments: "dark",
    });
  });
  it("show the strongest finding of a side", () => {
    const all = Object.fromEntries(SIDES.map((s) => [s, "checked"]));
    const lights = lightsOf(input(all, [["urls", "medium"], ["urls", "high"], ["content", "low"], ["sender", "medium"]]));
    expect(lights).toEqual({
      sender: "medium", urls: "high", authentication: "plain", content: "plain", attachments: "plain",
    });
  });
});

it("has four pieces on each side, all turned to the light", () => {
  for (const side of SIDES) expect(FACETS.filter((f) => f.side === side)).toHaveLength(4);
  for (const facet of FACETS) {
    expect(brightness(facet)).toBeGreaterThan(0);
    expect(brightness(facet)).toBeLessThanOrEqual(1);
  }
  expect(shade("#ffffff", 1)).toBe("rgb(255 255 255)");
});
