import type { AnalysisResult, Finding, Place, Severity } from "../../lib/api";

export interface NumberedFinding extends Finding {
  number: number;
}

export interface Mark {
  text: string;
  finding: NumberedFinding;
}

export interface Segment {
  text: string;
  /** The findings this piece of text triggered. Empty for ordinary text. */
  findings: NumberedFinding[];
}

/** Findings arrive strongest first, so the number is also the rank. */
export function numberFindings(result: AnalysisResult): NumberedFinding[] {
  return result.findings.map((finding, i) => ({ ...finding, number: i + 1 }));
}

/** Text to highlight at one place in the email. */
export function marksAt(findings: NumberedFinding[], place: Place): Mark[] {
  return findings.flatMap((finding) =>
    finding.evidence
      .filter((item) => item.place === place && item.mark)
      .map((item) => ({ text: item.mark, finding })),
  );
}

/** Findings that point at a place as a whole, such as a missing header. */
export function findingsAt(findings: NumberedFinding[], place: Place): NumberedFinding[] {
  return findings.filter((f) => f.evidence.some((item) => item.place === place));
}

/** Split text so that each piece is covered by the same findings. Overlaps are kept. */
export function segment(text: string, marks: Mark[]): Segment[] {
  const ranges = marks.flatMap((mark) => {
    const start = text.indexOf(mark.text);
    return start < 0 ? [] : [{ start, end: start + mark.text.length, finding: mark.finding }];
  });
  const cuts = [...new Set([0, text.length, ...ranges.flatMap((r) => [r.start, r.end])])];
  cuts.sort((a, b) => a - b);
  return cuts.slice(0, -1).map((start, i) => {
    const end = cuts[i + 1] ?? text.length;
    const covering = ranges.filter((r) => r.start <= start && r.end >= end).map((r) => r.finding);
    return { text: text.slice(start, end), findings: [...new Set(covering)] };
  });
}

const RANK: Record<Severity, number> = { high: 3, medium: 2, low: 1, info: 0 };

export function strongest(findings: NumberedFinding[]): Severity {
  return findings.reduce<Severity>(
    (best, f) => (RANK[f.severity] > RANK[best] ? f.severity : best),
    "info",
  );
}

export function findingToText(finding: NumberedFinding): string {
  return [
    `${finding.title} (${finding.severity}, ${finding.points} points)`,
    finding.description,
    ...finding.evidence.map((item) => `- ${item.label}: ${item.value}`),
  ].join("\n");
}

/** The whole result as defanged text, ready for a ticket. */
export function resultToText(result: AnalysisResult): string {
  return [
    `PhishGuard: ${VERDICTS[result.risk_class].word}, score ${result.score} of 100 (not a probability)`,
    `Subject: ${result.email.subject || "(none)"}`,
    `From: ${result.email.from_.join(", ") || "(none)"}`,
    `SHA-256: ${result.sha256}`,
    `Rules: ${result.versions.rules_config}, engine ${result.versions.engine}`,
    "",
    ...numberFindings(result).map((f) => `${f.number}. ${findingToText(f)}\n`),
    "Not checked or limited:",
    ...result.limitations.map((n) => `- ${n.message}`),
  ].join("\n");
}

/** How strong the sign of a rule is. */
export const SIGNS: Record<Severity, { text: string; color: string }> = {
  high: { text: "Strong", color: "text-critical" },
  medium: { text: "Moderate", color: "text-medium" },
  low: { text: "Weak", color: "text-muted" },
  info: { text: "Very weak", color: "text-muted" },
};

/** The five kinds of evidence, in the order of the checks. */
export const CATEGORY_NAMES = {
  sender: "Sender",
  authentication: "Authentication",
  urls: "Links",
  attachments: "Files",
  content: "Wording",
} as const;

export const VERDICTS = {
  LOW: { word: "Low", color: "text-low", advice: "Low means the rules found little or nothing. It does not mean the email is safe." },
  MEDIUM: { word: "Medium", color: "text-medium", advice: "Check the evidence before anyone acts on this email." },
  HIGH: { word: "High", color: "text-high", advice: "Treat it as phishing until the sender is confirmed another way." },
  CRITICAL: { word: "Critical", color: "text-critical", advice: "Treat it as phishing. Do not open its links or files." },
  INSUFFICIENT_EVIDENCE: {
    word: "Not enough evidence",
    color: "text-unknown",
    advice: "Too little could be checked. This does not mean the email is safe.",
  },
} as const;
