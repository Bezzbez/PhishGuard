import { expect, it } from "vitest";
import { inGroups, qrPath } from "./second-step";

it("draws each run of dark squares once", () => {
  expect(qrPath(["1101", "0000", "0010"])).toBe("M0 0h2v1h-2zM3 0h1v1h-1zM2 2h1v1h-1z");
});

it("groups the secret for typing", () => {
  expect(inGroups("ABCDEFGHIJ")).toBe("ABCD EFGH IJ");
});
