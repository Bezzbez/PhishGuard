import type { RiskClass } from "../../lib/api";
import { formatTime } from "../../lib/time";
import type { ChartColumn, ChartEmail } from "./api";

/** From the baseline up: what matters most is the easiest to compare. */
export const STACK: readonly { risk: RiskClass; fill: string }[] = [
  { risk: "CRITICAL", fill: "bg-chart-critical" },
  { risk: "HIGH", fill: "bg-chart-high" },
  { risk: "MEDIUM", fill: "bg-chart-medium" },
  { risk: "LOW", fill: "bg-chart-low" },
  { risk: "INSUFFICIENT_EVIDENCE", fill: "fill-unknown" },
];

export const PRESETS = [7, 30, 90, 365] as const;
const DEFAULT_DAYS = 30;
const DAY = 86_400_000;

type Counts = Partial<Record<RiskClass, number>>;

export const countOf = (counts: Counts, risk: RiskClass) => counts[risk] ?? 0;
export const fillOf = (risk: RiskClass) => STACK.find((s) => s.risk === risk)?.fill ?? "";

export const totalOf = (counts: Counts) => STACK.reduce((sum, s) => sum + countOf(counts, s.risk), 0);
export const flaggedOf = (counts: Counts) => countOf(counts, "CRITICAL") + countOf(counts, "HIGH");

export const isoDay = (time: number) => new Date(time).toISOString().slice(0, 10);

/** The address can hold anything that somebody typed. */
const realDay = (text: string | null) =>
  text && /^\d{4}-\d\d-\d\d$/.test(text) && !Number.isNaN(Date.parse(text)) ? text : null;

export interface Chosen {
  first: string;
  last: string;
  /** The preset that matches, if any. */
  preset: number | null;
}

/** The period in the page address. Days are in UTC, like in the history. */
export function chosenPeriod(params: URLSearchParams, now: number): Chosen {
  const today = isoDay(now);
  const first = realDay(params.get("first_day"));
  const last = realDay(params.get("last_day"));
  if (first || last) {
    const end = last || today;
    return { first: first || isoDay(Date.parse(end) - (DEFAULT_DAYS - 1) * DAY), last: end, preset: null };
  }
  const days = PRESETS.find((p) => String(p) === params.get("days")) ?? DEFAULT_DAYS;
  return { first: isoDay(now - (days - 1) * DAY), last: today, preset: days };
}

export const periodQuery = ({ first, last }: Chosen) =>
  new URLSearchParams({ first_day: first, last_day: last }).toString();

/** The same number of days, directly before. */
export function periodBefore({ first, last }: Chosen): Chosen | null {
  const days = Math.round((Date.parse(last) - Date.parse(first)) / DAY) + 1;
  const start = Date.parse(first) - days * DAY;
  if (days < 1 || start < Date.parse("2000-01-01")) return null;
  return { first: isoDay(start), last: isoDay(Date.parse(first) - DAY), preset: null };
}

export const daysOf = ({ first, last }: Chosen) => Math.round((Date.parse(last) - Date.parse(first)) / DAY) + 1;

const signed = (n: number) => (n > 0 ? `${n.toLocaleString("en")} more` : `${(-n).toLocaleString("en")} fewer`);

/** How the number of emails changed, in words. */
export function changeOf(now: number, before: number, days: number): string {
  const when = days === 1 ? "the day before" : `the ${days} days before`;
  if (before === 0) return `None in ${when}`;
  return now === before ? `The same as ${when}` : `${signed(now - before)} than ${when}`;
}

/** How the flagged share changed. Null when either period has too few emails to say anything. */
export function shareChange(now: Counts, before: Counts): string | null {
  const [a, b] = [totalOf(now), totalOf(before)];
  if (a < FEW || b < FEW) return null;
  const was = Math.round((100 * flaggedOf(before)) / b);
  const is = Math.round((100 * flaggedOf(now)) / a);
  return is === was ? `Also ${was}% before` : `${is > was ? "Up" : "Down"} from ${was}% before`;
}

const FEW = 20;

/** "just now", "5 min ago", "3 h ago", and the date for anything older than a day. */
export function ago(iso: string, now: number): string {
  const minutes = Math.floor((now - Date.parse(iso)) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 24 * 60) return `${Math.floor(minutes / 60)} h ago`;
  return formatTime(iso);
}

export function historyLink(first: string, last: string, risks: readonly RiskClass[] = []): string {
  const query = new URLSearchParams({ first_day: first, last_day: last });
  for (const risk of risks) query.append("risk", risk);
  return `/history?${query.toString()}`;
}

/** The top of the scale and its middle: round, whole numbers, never below the largest value. */
export function scale(largest: number): { top: number; ticks: number[] } {
  if (largest <= 1) return { top: 1, ticks: [0, 1] };
  const power = 10 ** Math.floor(Math.log10(largest));
  const step = [1, 2, 3, 4, 5, 6, 8, 10].find((s) => s * power >= largest) ?? 10;
  const top = step * power;
  return { top, ticks: Number.isInteger(top / 2) ? [0, top / 2, top] : [0, top] };
}

const date = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
const month = new Intl.DateTimeFormat("en-GB", { month: "short", year: "numeric", timeZone: "UTC" });
const full = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone: "UTC" });

export function columnName(column: ChartColumn, unit: "day" | "week" | "month"): string {
  const first = new Date(column.first_day);
  const last = new Date(column.last_day);
  if (column.first_day === column.last_day) return full.format(first);
  if (unit === "month" && first.getUTCDate() === 1 && isMonthEnd(last)) return month.format(first);
  return `${date.format(first)} to ${full.format(last)}`;
}

const isMonthEnd = (day: Date) => new Date(day.getTime() + DAY).getUTCDate() === 1;

export const axisName = (column: ChartColumn, unit: "day" | "week" | "month") =>
  (unit === "month" ? month : date).format(new Date(column.first_day));

/** Which columns get a label below: the last one, and others before it with even gaps. */
export function labelled(columns: number, room: number): number[] {
  const step = Math.max(1, Math.ceil(columns / room));
  const chosen: number[] = [];
  for (let i = columns - 1; i >= 0; i -= step) chosen.unshift(i);
  return chosen;
}

/** The room of one email in the chart, in pixels: a line and the gap beside it. */
const PITCH = { wide: 4, narrow: 3 };

export interface DrawnLine extends ChartEmail {
  /** The column of its day. */
  column: number;
  /** Pixels from the middle of that column. */
  shift: number;
}

/** One line per email, or null when the busiest day has no room for its lines. */
export function linesOf(
  emails: readonly ChartEmail[] | null,
  columns: readonly ChartColumn[],
  width: number,
): DrawnLine[] | null {
  if (!emails || columns.length === 0) return null;
  const busiest = Math.max(...columns.map((c) => totalOf(c.counts)));
  const pitch = width / columns.length >= (busiest + 1) * PITCH.wide ? PITCH.wide : PITCH.narrow;
  if (busiest * pitch > width / columns.length) return null;
  const places = new Map(columns.map((c, i) => [c.first_day, i]));
  const seen = new Map<string, number>();
  return emails.flatMap((email) => {
    const column = places.get(email.day);
    const day = column === undefined ? undefined : columns[column];
    if (column === undefined || !day) return [];
    const before = seen.get(email.day) ?? 0;
    seen.set(email.day, before + 1);
    return [{ ...email, column, shift: (before - (totalOf(day.counts) - 1) / 2) * pitch }];
  });
}

/** "in the last 30 days", or the chosen days. */
export function periodWords({ first, last, preset }: Chosen): string {
  if (preset) return preset === 365 ? "in the last year" : `in the last ${preset} days`;
  const day = (iso: string) => full.format(new Date(iso));
  return first === last ? `on ${day(first)}` : `from ${day(first)} to ${day(last)}`;
}
