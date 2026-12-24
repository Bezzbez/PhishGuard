import { type NumberedFinding, segment, strongest } from "./evidence";

const finding = (number: number, severity: NumberedFinding["severity"] = "low") =>
  ({ number, severity, rule_id: `r${number}`, evidence: [] }) as unknown as NumberedFinding;

describe("segment", () => {
  it("keeps the text intact", () => {
    const text = "Please verify your account within 24 hours.";
    const parts = segment(text, [
      { text: "verify your account", finding: finding(1) },
      { text: "within 24 hours", finding: finding(2) },
    ]);
    expect(parts.map((p) => p.text).join("")).toBe(text);
    expect(parts.filter((p) => p.findings.length > 0).map((p) => p.text)).toEqual([
      "verify your account",
      "within 24 hours",
    ]);
  });

  it("keeps both findings where marks overlap", () => {
    const parts = segment("abcdef", [
      { text: "abcd", finding: finding(1) },
      { text: "cdef", finding: finding(2) },
    ]);
    expect(parts.map((p) => [p.text, p.findings.map((f) => f.number)])).toEqual([
      ["ab", [1]],
      ["cd", [1, 2]],
      ["ef", [2]],
    ]);
  });

  it("ignores marks that are not in the text", () => {
    expect(segment("abc", [{ text: "zzz", finding: finding(1) }])).toEqual([
      { text: "abc", findings: [] },
    ]);
    expect(segment("", [])).toEqual([]);
  });
});

it("uses the strongest severity where findings share a mark", () => {
  expect(strongest([finding(1, "low"), finding(2, "high"), finding(3, "medium")])).toBe("high");
});
