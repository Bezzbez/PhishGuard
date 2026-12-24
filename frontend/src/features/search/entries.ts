import type { AnalysisItem, CaseItem } from "../../lib/api";
import { EXAMINE, type Page, type Role, menuOf } from "../../app/pages";

/** How many emails and cases are listed before "all of them". */
export const SHOWN = 5;

export type Entry =
  | { kind: "page"; id: string; to: string; page: Page }
  | { kind: "case"; id: string; to: string; item: CaseItem }
  | { kind: "email"; id: string; to: string; item: AnalysisItem }
  | { kind: "all"; id: string; to: string; text: string };

export interface Section {
  title: string;
  entries: Entry[];
}

interface Found<T> {
  items: T[];
  total: number;
}

/** One letter matches almost everything. One digit can be the number of a case. */
export const isSearchable = (text: string) => text.length > 1 || /^\d$/.test(text);

function pagesFor(text: string, role: Role): Page[] {
  const pages = [...(role === "viewer" ? [] : [EXAMINE]), ...menuOf(role).flatMap((g) => g.pages)];
  return pages.filter((p) => p.label.toLowerCase().includes(text.toLowerCase()));
}

/** What the list shows, in the order in which the arrow keys go through it. */
export function sectionsOf(
  text: string,
  role: Role,
  emails: Found<AnalysisItem> | undefined,
  cases: Found<CaseItem> | undefined,
): Section[] {
  const list = menuOf(role).flatMap((g) => g.pages).find((p) => p.to === "/history")?.label ?? "History";
  const all = (kind: string, path: string, found: Found<unknown>, where: string): Entry[] =>
    found.total > found.items.length
      ? [{ kind: "all", id: `all-${kind}`, to: `${path}?q=${encodeURIComponent(text)}`, text: `All ${found.total.toLocaleString("en")} in ${where}` }]
      : [];
  const sections: Section[] = [
    {
      title: "Cases",
      entries: cases
        ? [
            ...cases.items.map((item): Entry => ({ kind: "case", id: `case-${item.id}`, to: `/cases/${item.id}`, item })),
            ...all("cases", "/cases", cases, "Cases"),
          ]
        : [],
    },
    {
      title: "Emails",
      entries: emails
        ? [
            ...emails.items.map((item): Entry => ({ kind: "email", id: `email-${item.id}`, to: `/analyses/${item.id}`, item })),
            ...all("emails", "/history", emails, list),
          ]
        : [],
    },
    {
      title: "Pages",
      entries: pagesFor(text, role).map((page) => ({ kind: "page", id: `page-${page.to}`, to: page.to, page })),
    },
  ];
  return sections.filter((s) => s.entries.length > 0);
}

/** What was found, in a sentence for screen readers. */
export function summaryOf(emails: Found<unknown>, cases: Found<unknown>): string {
  const count = (n: number, one: string) => `${n.toLocaleString("en")} ${n === 1 ? one : `${one}s`}`;
  return `${count(emails.total, "email")} and ${count(cases.total, "case")} found.`;
}

/** The text before the match, the match, and the text after it. */
export function around(text: string, wanted: string): [string, string, string] {
  const at = wanted ? text.toLowerCase().indexOf(wanted.toLowerCase()) : -1;
  // A few letters change their length in lower case, and then the places would be wrong.
  if (at < 0 || text.toLowerCase().length !== text.length) return [text, "", ""];
  return [text.slice(0, at), text.slice(at, at + wanted.length), text.slice(at + wanted.length)];
}
