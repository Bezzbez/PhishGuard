import type { AnalysisItem, RiskClass } from "../../lib/api";
import type { BatchLine } from "./api";

export const MAX_EMAILS = 100;

// Unknown comes before Low: too little could be checked, so somebody has to look.
export const DANGER: readonly RiskClass[] = [
  "CRITICAL",
  "HIGH",
  "MEDIUM",
  "INSUFFICIENT_EVIDENCE",
  "LOW",
];

export interface BatchResult {
  analysis: AnalysisItem;
  /** Equal files share one analysis. */
  names: string[];
}

/** One entry for each analysis, the most dangerous first. */
export function resultsOf(lines: readonly BatchLine[]): BatchResult[] {
  const found = new Map<string, BatchResult>();
  for (const { analysis, name } of lines) {
    if (!analysis) continue;
    const known = found.get(analysis.id);
    if (known) known.names.push(name);
    else found.set(analysis.id, { analysis, names: [name] });
  }
  const rank = (r: BatchResult) => DANGER.indexOf(r.analysis.risk_class);
  return [...found.values()].sort(
    (a, b) => rank(a) - rank(b) || b.analysis.score - a.analysis.score,
  );
}

export const isCsv = (file: { name: string }) => /\.csv$/i.test(file.name);

/** Why these files cannot be submitted together, or null. */
export function problemWith(files: readonly { name: string }[]): string | null {
  if (files.length > 1 && files.some(isCsv)) {
    return "A CSV file already holds several emails. Choose it alone, without other files.";
  }
  if (files.length > MAX_EMAILS) {
    return `Choose at most ${MAX_EMAILS} files at once. You chose ${files.length}.`;
  }
  return null;
}

export const emails = (count: number) => (count === 1 ? "1 email" : `${count} emails`);
