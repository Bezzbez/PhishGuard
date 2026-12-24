import { expect, test } from "vitest";
import { CURVES, START, glassPath } from "./glass";

test("the outline is closed and the same on both sides", () => {
  expect(CURVES.at(-1)?.to).toEqual(START);
  const ends = CURVES.map((c) => c.to);
  for (const [x, y] of ends) expect(ends).toContainEqual([x === 0 ? 0 : -x, y]);
});

test("the still picture gets a complete path of the right size", () => {
  expect(glassPath(1)).toMatch(/^M0\.000 -1\.220C.*Z$/);
  expect(glassPath(0.5)).toContain("L0.500 -0.060");
  expect(glassPath(1)).not.toContain("NaN");
});
