import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, type KeyboardEvent, useId, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { Loading, LoadingRows } from "../../components/Loading";
import { SheetButton, SheetError } from "../../components/form";
import { Pager, SearchForm, Toggles } from "../../components/list";
import { useSay } from "../../components/messages";
import { CopyButton } from "../../components/ui";
import { formatTime } from "../../lib/time";
import { withFilter } from "../history/filters";
import {
  type Classification,
  type Indicator,
  type IndicatorDetails,
  classifyIndicator,
  fetchIndicator,
  fetchIndicators,
  indicatorExportUrl,
} from "./api";
import {
  CLASSES,
  KINDS,
  classOf,
  emailCount,
  indicatorFilters,
  indicatorQuery,
  kindLabel,
  withOpen,
} from "./indicators";
import { Judgement } from "./Judgement";
import { Related } from "./Related";

/** The arrow keys move between the rows, like in History. Enter opens one, and Escape closes it. */
function steer(event: KeyboardEvent<HTMLOListElement>, close: () => void) {
  const rows = [...event.currentTarget.querySelectorAll<HTMLButtonElement>("button[data-row]")];
  const at = rows.findIndex((row) => row === event.target);
  if (at < 0) return;
  const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: rows.length - 1 }[event.key];
  if (to !== undefined) {
    event.preventDefault();
    rows[to]?.focus();
  } else if (event.key === "Escape" && rows[at]?.ariaExpanded === "true") close();
}

export function IndicatorsPage() {
  const [params, setParams] = useSearchParams();
  const query = indicatorQuery(params);
  const list = useQuery({
    queryKey: ["indicators", query],
    queryFn: () => fetchIndicators(query),
    placeholderData: keepPreviousData,
    refetchOnMount: "always",
  });
  const total = list.data?.total ?? 0;
  const filtered = ["q", "kind", "classification", "repeated"].some((key) => params.get(key));
  const set = (key: string, values: readonly string[]) =>
    setParams(withOpen(withFilter(params, key, values), null));
  const open = params.get("open");
  return (
    <main className="mx-auto max-w-[1400px] px-4 pt-8 pb-24 sm:px-8">
      <h1 className="page-title">Indicators</h1>
      <p className="mt-5 max-w-2xl text-muted">
        Domains, links, senders and files from the emails examined on this server, to see what keeps coming back. Seen
        here does not mean malicious, and nothing here comes from an external list.
      </p>
      <Filters params={params} onChange={set} />

      <div className="mt-10 flex min-h-11 flex-wrap items-center justify-between gap-x-6">
        <p role="status" className="text-muted">
          {list.data ? `${total.toLocaleString("en")} ${total === 1 ? "indicator" : "indicators"}` : ""}
        </p>
        <div className="flex flex-wrap gap-x-6 text-sm text-lens">
          {filtered && total > 0 && (
            <button type="button" onClick={() => setParams({})} className="min-h-11 hover:underline">
              Clear the filters
            </button>
          )}
          <Link to="/allowlist" className="flex min-h-11 items-center hover:underline">
            Trusted domains
          </Link>
          {total > 0 && (
            <a
              href={indicatorExportUrl(indicatorFilters(params).toString())}
              download
              className="flex min-h-11 items-center hover:underline"
            >
              Export this list as CSV
            </a>
          )}
        </div>
      </div>
      {list.isError && (
        <p role="alert" className="problem">
          {list.error.message}
        </p>
      )}
      {list.isPending && <LoadingRows text="Loading the indicators…" />}
      {list.data && list.data.items.length > 0 && (
        <ol
          aria-label="Indicators"
          onKeyDown={(event) => steer(event, () => setParams(withOpen(params, null), { replace: true }))}
          className={`border-t border-line ${list.isPlaceholderData ? "opacity-50" : ""}`}
        >
          {list.data.items.map((item) => (
            <Row
              key={item.id}
              item={item}
              open={open === item.id}
              onToggle={() =>
                setParams(withOpen(params, open === item.id ? null : item.id), { replace: true })
              }
            />
          ))}
        </ol>
      )}
      {list.data && list.data.items.length === 0 && (
        <div className="border-t border-line py-12">
          <p className="text-2xl font-semibold tracking-[-0.025em]">
            {total > 0
              ? "This page is past the end of the list."
              : filtered
                ? "No indicator matches these filters."
                : "No indicator has been seen yet."}
          </p>
          {total === 0 && !filtered && (
            <p className="mt-3 max-w-prose text-muted">
              They are collected from every examined email. The more emails you examine, the more this page can tell.
            </p>
          )}
          {total > 0 || filtered ? (
            <button type="button" onClick={() => setParams({})} className="mt-4 min-h-11 text-lens hover:underline">
              Show everything
            </button>
          ) : (
            <Link to="/" className="mt-4 inline-flex min-h-11 items-center text-lens hover:underline">
              Examine an email
            </Link>
          )}
        </div>
      )}
      <Pager params={params} total={total} onChange={(next) => setParams(withOpen(next, null))} />
    </main>
  );
}

function Filters({
  params,
  onChange,
}: {
  params: URLSearchParams;
  onChange: (key: string, values: readonly string[]) => void;
}) {
  return (
    <div className="mt-8 space-y-6">
      <SearchForm
        label="Search domain, link, address or file hash"
        placeholder="Domain, link, address or hash"
        value={params.get("q") ?? ""}
        onSearch={(text) => onChange("q", [text])}
      />
      <div className="flex flex-wrap items-end gap-x-8 gap-y-4 text-sm">
        <Toggles
          label="Kind"
          options={KINDS}
          chosen={params.getAll("kind")}
          onChange={(kinds) => onChange("kind", kinds)}
        />
        <Toggles
          label="Classified as"
          options={CLASSES}
          chosen={params.getAll("classification")}
          onChange={(classes) => onChange("classification", classes)}
        />
        <label className="text-muted">
          Order
          <select
            value={params.get("sort") ?? "last_seen"}
            onChange={(e) => onChange("sort", [e.target.value])}
            className="block h-11 border-b border-muted bg-bench text-base text-ink sm:text-sm"
          >
            <option value="last_seen">Seen last first</option>
            <option value="first_seen">Newest first</option>
            <option value="emails">Most emails first</option>
          </select>
        </label>
        <label className="flex min-h-11 items-center gap-2">
          <input
            type="checkbox"
            checked={params.get("repeated") === "true"}
            onChange={(e) => onChange("repeated", e.target.checked ? ["true"] : [])}
            className="size-5 accent-lens"
          />
          In more than one email
        </label>
      </div>
    </div>
  );
}

function Row({ item, open, onToggle }: { item: Indicator; open: boolean; onToggle: () => void }) {
  const id = useId();
  const once = item.first_seen === item.last_seen;
  return (
    <li className="border-b border-line">
      <div className="relative grid gap-x-8 gap-y-1 py-4 hover:bg-raised sm:grid-cols-[10rem_minmax(0,1fr)_13rem] sm:items-center">
        <Judgement item={item} />
        <div className="min-w-0">
          <button
            type="button"
            data-row
            aria-expanded={open}
            aria-controls={open ? id : undefined}
            onClick={onToggle}
            className={`text-left font-mono text-sm break-all [font-variant-ligatures:none] after:absolute after:inset-0 ${open ? "" : "line-clamp-2"}`}
          >
            {item.value}
          </button>
          <p className="text-sm text-muted">{kindLabel(item.kind)}</p>
        </div>
        <p className="text-sm text-muted sm:text-right">
          {item.last_seen ? (
            <>
              <span className={`tabular-nums ${item.emails > 1 ? "text-base font-semibold text-ink" : ""}`}>
                {emailCount(item.emails)}
              </span>
              {item.first_seen && !once && (
                <span className="block">
                  first <time dateTime={item.first_seen}>{formatTime(item.first_seen)}</time>
                </span>
              )}
              <span className="block">
                {once ? "seen" : "last"} <time dateTime={item.last_seen}>{formatTime(item.last_seen)}</time>
              </span>
            </>
          ) : (
            "Its emails were deleted"
          )}
        </p>
      </div>
      {open && (
        <div id={id} className="pt-3 pb-10 sm:ml-[12rem]">
          <Details id={item.id} />
        </div>
      )}
    </li>
  );
}

function Details({ id }: { id: string }) {
  const one = useQuery({
    queryKey: ["indicator", id],
    queryFn: () => fetchIndicator(id),
    refetchOnMount: "always",
  });
  if (one.isPending) {
    return (
      <Loading text="Loading its emails…">
        <div className="grid gap-x-16 gap-y-8 lg:grid-cols-[minmax(0,1fr)_24rem]">
          <div className="h-40 bg-raised" />
          <div className="h-72 bg-raised" />
        </div>
      </Loading>
    );
  }
  if (!one.data) {
    return (
      <p role="alert" className="text-sm problem">
        {one.error?.message}
      </p>
    );
  }
  const item = one.data;
  return (
    <div className="grid grid-cols-1 gap-x-16 gap-y-8 lg:grid-cols-[minmax(0,1fr)_24rem]">
      <div className="min-w-0">
        <CopyButton text={item.value} label="Copy it" />
        {item.classified_at && (
          <p className="mt-3 max-w-prose break-words">
            “{item.reason}”
            <span className="block text-sm text-person">
              {classOf(item.classification).label}, according to {item.classified_by},{" "}
              <time dateTime={item.classified_at}>{formatTime(item.classified_at)}</time>
            </span>
          </p>
        )}
        <div className="mt-4">
          <h2 className="mb-1 text-sm text-muted">
            {item.analyses.length > 0 ? "Seen in" : "Its emails were deleted. What a person decided about it stays."}
          </h2>
          <Related item={item} />
        </div>
        {item.emails > item.analyses.length && (
          <p className="mt-2 text-sm text-muted">Only the newest {item.analyses.length} emails are listed.</p>
        )}
      </div>
      <ClassifyForm key={item.classified_at} item={item} />
    </div>
  );
}

function ClassifyForm({ item }: { item: IndicatorDetails }) {
  const id = useId();
  const client = useQueryClient();
  const say = useSay();
  const [chosen, setChosen] = useState<Classification | null>(item.classified_at ? item.classification : null);
  const [reason, setReason] = useState("");
  const save = useMutation({
    mutationFn: (classification: Classification) => classifyIndicator(item.id, { classification, reason }),
    onSuccess: (_, classification) => {
      say(`Classified as ${classOf(classification).label}.`);
      return Promise.all(
        ["indicators", "indicator", "seen"].map((key) => client.invalidateQueries({ queryKey: [key] })),
      );
    },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (chosen) save.mutate(chosen);
  };
  return (
    <form onSubmit={submit} className="sheet self-start p-5 sm:p-6">
      <fieldset>
        <legend className="font-semibold">What is it?</legend>
        {CLASSES.map((c) => (
          <label key={c.id} className="flex min-h-11 items-center gap-3">
            <input
              type="radio"
              name={`${id}-class`}
              required
              checked={chosen === c.id}
              onChange={() => setChosen(c.id)}
              className="size-5 shrink-0 accent-sheet-ink"
            />
            <span>
              <span className="font-medium">{c.label}</span>{" "}
              <span className="text-sm text-sheet-muted">{c.hint}</span>
            </span>
          </label>
        ))}
      </fieldset>
      <label htmlFor={`${id}-reason`} className="mt-3 block font-medium">
        Why?
      </label>
      <textarea
        id={`${id}-reason`}
        required
        maxLength={1000}
        rows={2}
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        aria-describedby={`${id}-hint`}
        className="mt-1 block w-full resize-y border-b-2 border-sheet-ink bg-transparent text-base outline-offset-2"
      />
      <p id={`${id}-hint`} className="mt-2 mb-4 text-sm text-sheet-muted">
        Analysts see this when another email contains it. It never changes a score.
      </p>
      {save.isError && (
        <div className="mb-4">
          <SheetError>{save.error.message}</SheetError>
        </div>
      )}
      <SheetButton busy={save.isPending}>{save.isPending ? "Saving…" : "Save"}</SheetButton>
    </form>
  );
}
