import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { Loading } from "../../components/Loading";
import { fetchHistory } from "../../lib/api";
import { formatTime } from "../../lib/time";
import { VERDICTS } from "../analysis/evidence";
import { STATUS_LABEL } from "../cases/cases";
import { type RuleEmails, type Stats, fetchStats, fetchStatus, statsExportUrl } from "./api";
import {
  type Chosen,
  PRESETS,
  STACK,
  changeOf,
  chosenPeriod,
  columnName,
  countOf,
  daysOf,
  flaggedOf,
  historyLink,
  isoDay,
  periodBefore,
  periodQuery,
  periodWords,
  shareChange,
  totalOf,
} from "./dashboard";
import { FirstEmail } from "./FirstEmail";
import { Latest } from "./Latest";
import { REFRESH_MS, useCount, useNow } from "./live";
import { VolumeChart } from "./VolumeChart";
import { Waiting } from "./Waiting";

const H2 = "text-2xl font-semibold tracking-[-0.025em]";
const LINK = "inline-flex min-h-11 items-center text-lens hover:underline";
const number = (n: number) => n.toLocaleString("en");
const emails = (n: number) => `${number(n)} ${n === 1 ? "email" : "emails"}`;

export function DashboardPage({ admin }: { admin: boolean }) {
  // The period lives in the address, so reload and bookmarks keep it.
  const [params, setParams] = useSearchParams();
  const now = useNow(30_000);
  const [paused, setPaused] = useState(false);
  const chosen = chosenPeriod(params, now);
  const query = periodQuery(chosen);
  // A period in the past cannot change, except when somebody deletes an email.
  const current = chosen.last >= isoDay(now);
  const live = current && !paused;
  const stats = useQuery({
    queryKey: ["stats", query],
    queryFn: () => fetchStats(query),
    placeholderData: keepPreviousData,
    refetchOnMount: "always",
    refetchInterval: live && REFRESH_MS,
  });
  const before = periodBefore(chosen);
  const earlier = useQuery({
    queryKey: ["stats", before && periodQuery(before)],
    queryFn: () => fetchStats(before ? periodQuery(before) : ""),
    enabled: before !== null,
    staleTime: 5 * 60_000,
  });
  const total = stats.data ? totalOf(stats.data.counts) : null;
  // An empty period can mean that nothing was ever examined.
  const ever = useQuery({
    queryKey: ["latest", "ever"],
    queryFn: () => fetchHistory("limit=1"),
    enabled: total === 0,
    refetchOnMount: "always",
  });
  const first = total === 0 && ever.data?.total === 0;
  return (
    <main className="mx-auto max-w-[1400px] px-4 pt-8 pb-24 sm:px-8">
      <div className="flex flex-wrap items-center gap-x-10 gap-y-2">
        <h1 className="page-title mr-auto">Dashboard</h1>
        {!first && current && (
          <Live paused={paused} failed={stats.isError} at={stats.dataUpdatedAt} onChange={setPaused} />
        )}
        {!first && <Period chosen={chosen} onChange={(next) => setParams(next)} />}
      </div>
      {stats.isError && (
        <p role="alert" className="mt-8 problem">
          {stats.error.message}
        </p>
      )}
      {stats.isPending && (
        <Loading text="Counting…">
          <div className="mt-10 grid gap-x-14 gap-y-10 xl:grid-cols-[minmax(0,1fr)_31rem]">
            <div className="h-[34rem] bg-raised" />
            <div className="h-[34rem] bg-raised" />
          </div>
        </Loading>
      )}
      {first && <FirstEmail />}
      {/* Numbers that are loaded stay when only a later refresh fails. */}
      {stats.data && !first && (total !== 0 || !ever.isPending) && (
        <>
          <div className="mt-9 grid grid-cols-1 gap-x-14 gap-y-12 xl:grid-cols-[minmax(0,1fr)_31rem]">
            <div className={`transition-opacity duration-200 ${stats.isPlaceholderData ? "opacity-50" : ""}`}>
              {total === 0 ? (
                <Nothing chosen={chosen} />
              ) : (
                <Numbers stats={stats.data} earlier={earlier.data} chosen={chosen} query={query} />
              )}
            </div>
            <Waiting live={live} />
          </div>
          <div className="mt-14 grid grid-cols-1 gap-x-14 gap-y-12 lg:grid-cols-[minmax(0,1fr)_23.5rem]">
            {total === 0 ? <div className="hidden lg:block" /> : <Latest query={query} live={live} />}
            <div className="space-y-10">
              {total !== 0 && <Agreement stats={stats.data} />}
              <Cases stats={stats.data} />
            </div>
          </div>
          {total !== 0 && <Details stats={stats.data} />}
        </>
      )}
      {admin && <System />}
    </main>
  );
}

/** Says whether the numbers renew themselves, and lets people stop that. */
function Live({
  paused,
  failed,
  at,
  onChange,
}: {
  paused: boolean;
  failed: boolean;
  at: number;
  onChange: (paused: boolean) => void;
}) {
  const now = useNow(1000);
  const seconds = Math.max(0, Math.round((now - at) / 1000));
  const age = seconds < 5 ? "just now" : seconds < 90 ? `${seconds} s ago` : `${Math.round(seconds / 60)} min ago`;
  const state = failed ? "Not updating" : paused ? "Paused" : "Live";
  return (
    <div className="flex flex-wrap items-center gap-x-3 text-sm">
      <span
        aria-hidden
        className={`size-2 rounded-full ${failed || paused ? "border border-muted" : "beat bg-ink"}`}
      />
      <span className="font-medium">{state}</span>
      {at > 0 && <span className="min-w-36 text-muted tabular-nums">Updated {age}</span>}
      <button type="button" onClick={() => onChange(!paused)} className="min-h-11 px-2 text-lens hover:underline">
        {paused ? "Resume updates" : "Pause updates"}
      </button>
    </div>
  );
}

function Period({ chosen, onChange }: { chosen: Chosen; onChange: (next: Record<string, string>) => void }) {
  const day = (key: "first_day" | "last_day", value: string) => {
    if (value) onChange({ first_day: chosen.first, last_day: chosen.last, [key]: value });
  };
  const [open, setOpen] = useState(chosen.preset === null);
  return (
    <div role="group" aria-label="Period" className="flex flex-wrap items-center text-sm">
      <div className="-ml-3 flex flex-wrap sm:ml-0">
        {PRESETS.map((days) => (
          <button
            key={days}
            type="button"
            aria-pressed={chosen.preset === days}
            onClick={() => {
              setOpen(false);
              onChange({ days: String(days) });
            }}
            className="min-h-11 px-3 text-muted transition-colors duration-200 hover:text-ink aria-pressed:bg-sheet aria-pressed:font-medium aria-pressed:text-sheet-ink"
          >
            {days === 365 ? "1 year" : `${days} days`}
          </button>
        ))}
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
          className="min-h-11 px-3 text-lens hover:underline"
        >
          Other dates
        </button>
      </div>
      {open && (
        <div className="arrive flex gap-6 sm:ml-4">
          {(["first_day", "last_day"] as const).map((key) => (
            <label key={key} className="text-muted">
              {key === "first_day" ? "From (UTC)" : "Until (UTC)"}
              <input
                type="date"
                value={key === "first_day" ? chosen.first : chosen.last}
                onChange={(e) => day(key, e.target.value)}
                className="block h-11 border-b border-muted bg-transparent text-base text-ink sm:text-sm"
              />
            </label>
          ))}
        </div>
      )}
    </div>
  );
}

/** Nothing in this period, or nothing at all yet. */
function Nothing({ chosen }: { chosen: Chosen }) {
  return (
    <div className="arrive">
      <p className="section-title">Nothing was examined {periodWords(chosen)}.</p>
      <p className="mt-2 text-muted">Choose other dates above, or examine an email.</p>
      <Link to="/" className={`mt-1 ${LINK}`}>
        Examine an email
      </Link>
    </div>
  );
}

function Numbers({
  stats,
  earlier,
  chosen,
  query,
}: {
  stats: Stats;
  earlier: Stats | undefined;
  chosen: Chosen;
  query: string;
}) {
  const total = totalOf(stats.counts);
  const flagged = flaggedOf(stats.counts);
  const share = earlier && shareChange(stats.counts, earlier.counts);
  return (
    <div className="min-w-0">
      <p className="verdict-word -ml-1.5 tabular-nums">
        <Counting value={flagged} />
      </p>
      <p className="mt-6 max-w-xl text-balance text-[1.375rem] leading-tight font-semibold tracking-[-0.02em]">
        of {number(total)} {total === 1 ? "email" : "emails"} {total === 1 || flagged === 1 ? "was" : "were"} rated High
        or Critical {periodWords(chosen)}.
      </p>
      <p className="mt-3 min-h-10 text-sm text-muted">
        {earlier && (
          <span className="arrive block">
            Examined: {lower(changeOf(total, totalOf(earlier.counts), daysOf(chosen)))}.
            {share && ` Share rated High or Critical: ${lower(share)}.`}
          </span>
        )}
      </p>
      <div className="mt-6">
        <VolumeChart stats={stats}>
          <div className="mt-1 flex flex-wrap items-center gap-x-6 text-sm">
            <p className="text-muted">Low does not mean the email is safe.</p>
            <a href={statsExportUrl(query)} download className={LINK}>
              Export all numbers as CSV
            </a>
          </div>
          <Table stats={stats} />
        </VolumeChart>
      </div>
    </div>
  );
}

const lower = (text: string) => text.charAt(0).toLowerCase() + text.slice(1);

function Details({ stats }: { stats: Stats }) {
  const { first_day: first, last_day: last } = stats;
  return (
    <div className="mt-14 grid grid-cols-1 gap-x-9 gap-y-12 md:grid-cols-2 2xl:grid-cols-4">
      <Ranking
        title="Rules that fired most"
        note="One email can trigger several rules. A rule that fires is a sign, not proof."
        rows={rulesAsRows(stats.rules)}
        none="No rule fired."
      />
      <Ranking
        title="Suspicious link domains"
        note="Domains whose links triggered a rule, in emails rated High or Critical."
        rows={stats.domains.map((d) => ({
          id: d.domain,
          name: d.domain,
          count: d.emails,
          raw: true,
          to: `${historyLink(first, last, ["CRITICAL", "HIGH"])}&q=${encodeURIComponent(d.domain)}`,
        }))}
        none="There were none."
      />
      <Ranking
        title="Authentication problems"
        note="Only what a trusted server reported or PhishGuard verified itself."
        rows={rulesAsRows(stats.authentication)}
        none="No authentication rule fired. Results from servers you do not trust are not counted."
      />
      <Ranking
        title="Attachment warnings"
        note="Files are never opened. These rules look at their names and types."
        rows={rulesAsRows(stats.attachments)}
        none="No attachment rule fired."
      />
    </div>
  );
}

/** Moves to a new number. Screen readers get only the real one. */
function Counting({ value }: { value: number }) {
  const shown = useCount(value);
  return (
    <>
      <span aria-hidden>{number(shown)}</span>
      <span className="sr-only">{number(value)}</span>
    </>
  );
}

function Table({ stats }: { stats: Stats }) {
  const filled = stats.columns.filter((c) => totalOf(c.counts) > 0);
  return (
    <details className="-mt-1 text-sm">
      <summary className="inline-flex min-h-11 items-center text-lens hover:underline">Show as a table</summary>
      <div tabIndex={0} role="region" aria-label="Emails over time, as a table" className="overflow-x-auto">
        <table className="mt-2 w-full min-w-[40rem] text-left tabular-nums">
          <thead className="text-muted">
            <tr>
              <th scope="col" className="py-2 pr-4 font-normal">
                Days (UTC)
              </th>
              {STACK.map((s) => (
                <th key={s.risk} scope="col" className="py-2 pr-4 text-right font-normal">
                  {VERDICTS[s.risk].word}
                </th>
              ))}
              <th scope="col" className="py-2 text-right font-normal">
                All
              </th>
            </tr>
          </thead>
          <tbody>
            {filled.map((c) => (
              <tr key={c.first_day} className="border-t border-line">
                <th scope="row" className="py-2 pr-4 font-normal">
                  {columnName(c, stats.unit)}
                </th>
                {STACK.map((s) => (
                  <td key={s.risk} className="py-2 pr-4 text-right">
                    {number(countOf(c.counts, s.risk))}
                  </td>
                ))}
                <td className="py-2 text-right font-semibold">{number(totalOf(c.counts))}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {filled.length < stats.columns.length && (
        <p className="mt-3 text-muted">The table leaves out every {stats.unit} without an email.</p>
      )}
    </details>
  );
}

interface Row {
  id: string;
  name: string;
  count: number;
  raw?: boolean;
  to?: string;
}

const rulesAsRows = (rules: readonly RuleEmails[]): Row[] =>
  rules.map((r) => ({ id: r.rule_id, name: r.title, count: r.emails }));

function Ranking({ title, note, rows, none }: { title: string; note: string; rows: readonly Row[]; none: string }) {
  return (
    <section aria-label={title} className="min-w-0">
      <h2 className="text-lg font-semibold tracking-[-0.02em]">{title}</h2>
      {rows.length === 0 ? (
        <p className="mt-3 border-t border-line py-3 text-[15px] text-muted">{none}</p>
      ) : (
        <>
          <ol className="mt-3 border-t border-line">
            {rows.map((row) => (
              <li
                key={row.id}
                className={`relative flex min-h-11 items-center justify-between gap-5 border-b border-line py-2 text-[15px] transition-colors duration-200 ${row.to ? "hover:bg-raised" : ""}`}
              >
                <span className={`min-w-0 ${row.raw ? "font-mono text-sm break-all" : "break-words"}`}>
                  {row.to ? (
                    <Link to={row.to} className="text-lens after:absolute after:inset-0 hover:underline">
                      {row.name}
                    </Link>
                  ) : (
                    row.name
                  )}
                </span>
                <span className="shrink-0 tabular-nums">
                  <Counting value={row.count} />
                  <span className="sr-only"> {row.count === 1 ? "email" : "emails"}</span>
                </span>
              </li>
            ))}
          </ol>
          <p className="mt-3 text-sm text-muted">{note} The numbers count emails.</p>
        </>
      )}
    </section>
  );
}

function Agreement({ stats }: { stats: Stats }) {
  const { judged, unsure, missed, false_alarms: alarms } = stats.agreement;
  const decided = judged - unsure;
  return (
    <section aria-label="Analysts and rules">
      <h2 className="section-title">Analysts and rules</h2>
      {decided === 0 ? (
        <p className="mt-3 text-muted">
          No analyst has decided on an email of this period yet, so nothing can be compared.
        </p>
      ) : (
        <p className="mt-3 border-l-4 border-person pl-4 text-muted">
          <span className="block font-semibold text-person">
            Analysts disagreed with the rules on {number(missed + alarms)} of {emails(decided)}.
          </span>
          {number(missed)} missed phishing, {number(alarms)} {alarms === 1 ? "false alarm" : "false alarms"}
          {unsure > 0 && `. On ${number(unsure)} more they were not sure`}.
        </p>
      )}
      <Link to="/disagreements" className={`mt-1 text-sm ${LINK}`}>
        All disagreements
      </Link>
    </section>
  );
}

function Cases({ stats }: { stats: Stats }) {
  const { counts, recent } = stats.open_cases;
  const open = Object.values(counts).reduce((sum, n) => sum + n, 0);
  return (
    <section aria-label="Open cases">
      <h2 className="section-title">
        {open === 0 ? "No open cases" : `${number(open)} open ${open === 1 ? "case" : "cases"} now`}
      </h2>
      {open > 0 && (
        <ol aria-label="Cases changed last" className="mt-3 border-t border-line">
          {recent.map((c) => (
            <li
              key={c.id}
              className="relative flex min-h-11 items-center gap-3 border-b border-line py-2 text-[15px] transition-colors duration-200 hover:bg-raised"
            >
              <span className="font-mono text-sm text-muted">{c.number}</span>
              <Link to={`/cases/${c.id}`} className="min-w-0 flex-1 truncate font-medium after:absolute after:inset-0">
                {c.title}
              </Link>
              <span className="shrink-0 text-[13px] text-muted">{STATUS_LABEL[c.status]}</span>
            </li>
          ))}
        </ol>
      )}
      <Link to="/cases" className={`mt-1 text-sm ${LINK}`}>
        All cases
      </Link>
    </section>
  );
}

function System() {
  const status = useQuery({ queryKey: ["status"], queryFn: fetchStatus, refetchInterval: 10_000 });
  const s = status.data;
  const rows: { name: string; value: ReactNode; bad?: boolean }[] = s
    ? [
        // Both had to work for this answer to arrive.
        { name: "Server and database", value: status.isError ? "Not answering" : "Working", bad: status.isError },
        {
          name: "Worker",
          value: s.worker_running
            ? "Running"
            : s.worker_seen_at
              ? `Not running since ${formatTime(s.worker_seen_at)}. New emails wait.`
              : "Has never run. New emails wait.",
          bad: !s.worker_running,
        },
        {
          name: "Waiting emails",
          value: s.oldest_waiting_since
            ? `${number(s.waiting)}, the first since ${formatTime(s.oldest_waiting_since)}`
            : "None",
        },
        { name: "Rules", value: s.rules_version },
        { name: "Engine", value: s.engine_version },
        { name: "Machine learning", value: s.model_version ?? "Not used" },
      ]
    : [];
  return (
    <section aria-label="System" className="mt-16 border-t border-line pt-6">
      <h2 className={H2}>System</h2>
      {status.isPending && <p role="status" className="mt-3 text-muted">Checking…</p>}
      {status.isError && (
        <p role="alert" className="mt-3 problem">
          {status.error.message}
        </p>
      )}
      <dl className="mt-4 grid gap-x-16 gap-y-4 sm:grid-cols-2 lg:grid-cols-3">
        {rows.map((r) => (
          <div key={r.name}>
            <dt className="text-sm text-muted">{r.name}</dt>
            <dd className={r.bad ? "problem" : ""}>{r.value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
