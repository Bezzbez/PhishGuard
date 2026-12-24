/** Emails that the preview of a report names. The report itself holds all of them. */
export const SHOWN_EMAILS = 5;
const SHOWN_FINDINGS = 3;

export const count = (n: number, what: string) => `${n === 0 ? "No" : n.toLocaleString("en")} ${what}${n === 1 ? "" : "s"}`;

export function findingWords(titles: readonly string[]): string {
  if (titles.length === 0) return "No findings";
  const rest = titles.length - SHOWN_FINDINGS;
  const named = titles.slice(0, SHOWN_FINDINGS).join(", ");
  return `${count(titles.length, "finding")}: ${named}${rest > 0 ? ` and ${rest} more` : ""}`;
}
