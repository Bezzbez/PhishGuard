import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { LoadingRows } from "../../components/Loading";
import { Field, SheetButton, SheetError } from "../../components/form";
import { Pager } from "../../components/list";
import { useSay } from "../../components/messages";
import { DangerButton } from "../../components/ui";
import { formatTime } from "../../lib/time";
import { paged } from "../history/filters";
import { type TrustedDomain, fetchAllowlist, stopTrusting, trustDomain } from "./api";
import { daysLeft, endsIn, expiryDays } from "./indicators";

// Trust ends at midnight UTC, so the day must not shift to the time zone of the reader.
const day = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone: "UTC" });

/** From here on, the days that are left stand out. */
const SOON = 14;

const useRefresh = () => {
  const client = useQueryClient();
  return () =>
    Promise.all(["allowlist", "seen"].map((key) => client.invalidateQueries({ queryKey: [key] })));
};

export function AllowlistPage() {
  const [params, setParams] = useSearchParams();
  const query = paged(new URLSearchParams(), params);
  const refresh = useRefresh();
  const list = useQuery({
    queryKey: ["allowlist", query],
    queryFn: () => fetchAllowlist(query),
    placeholderData: keepPreviousData,
    refetchOnMount: "always",
  });
  const say = useSay();
  const count = useRef<HTMLParagraphElement>(null);
  const [now] = useState(() => new Date());
  const remove = useMutation({
    mutationFn: (entry: TrustedDomain) => stopTrusting(entry.id),
    onSuccess: (_, entry) => {
      say(`${entry.domain} is not trusted any more.`);
      // The button that was pressed disappears with its row.
      count.current?.focus();
    },
    onSettled: refresh,
  });
  const total = list.data?.total ?? 0;
  return (
    <main className="mx-auto max-w-[1400px] px-4 pt-8 pb-24 sm:px-8">
      <h1 className="page-title">Trusted domains</h1>
      <p className="mt-5 max-w-2xl text-muted">
        Domains that your organization works with, so that routine mail from them causes less noise. Each one has a
        reason and an end date.
      </p>
      <Link to="/indicators" className="mt-3 inline-flex min-h-11 items-center text-sm text-lens hover:underline">
        Back to the indicators
      </Link>
      <Effects />
      {remove.isError && (
        <p role="alert" className="mt-4 problem">
          {remove.error.message}
        </p>
      )}
      <div className="mt-14 grid grid-cols-1 gap-x-16 gap-y-12 lg:grid-cols-[minmax(0,1fr)_24rem]">
        <section aria-label="Trusted domains">
          <p ref={count} tabIndex={-1} role="status" className="min-h-9 text-muted">
            {list.data ? `${total.toLocaleString("en")} ${total === 1 ? "domain" : "domains"}` : ""}
          </p>
          {list.isPending && <LoadingRows text="Loading the domains…" rows={3} />}
          {list.isError && (
            <p role="alert" className="problem">
              {list.error.message}
            </p>
          )}
          {list.data && list.data.items.length > 0 && (
            <ul aria-label="Domains" className={`border-t border-line ${list.isPlaceholderData ? "opacity-50" : ""}`}>
              {list.data.items.map((entry) => (
                <Row
                  key={entry.id}
                  entry={entry}
                  now={now}
                  busy={remove.isPending}
                  onRemove={() => remove.mutate(entry)}
                />
              ))}
            </ul>
          )}
          {list.data && list.data.items.length === 0 && (
            <div className="border-t border-line py-12">
              <p className="text-2xl font-semibold tracking-[-0.025em]">
                {total > 0 ? "This page is past the end of the list." : "No domain is trusted."}
              </p>
              {total > 0 ? (
                <button type="button" onClick={() => setParams({})} className="mt-4 min-h-11 text-lens hover:underline">
                  Go to the first page
                </button>
              ) : (
                <p className="mt-3 max-w-prose text-muted">
                  Trust hides findings, so add a domain only when its harmless mail keeps causing the same weak findings.
                </p>
              )}
            </div>
          )}
          <Pager params={params} total={total} onChange={setParams} />
        </section>
        <TrustForm />
      </div>
    </main>
  );
}

function Row({
  entry,
  now,
  busy,
  onRemove,
}: {
  entry: TrustedDomain;
  now: Date;
  busy: boolean;
  onRemove: () => void;
}) {
  // "kept" gives the keyboard its place back after "Keep it".
  const [step, setStep] = useState<"idle" | "asking" | "kept">("idle");
  const left = entry.expired ? null : daysLeft(entry.expires_at, now);
  return (
    <li className="border-b border-line py-5">
      <div className="grid gap-x-8 gap-y-3 sm:grid-cols-[minmax(0,1fr)_auto]">
        <div className="min-w-0">
          <p className={`font-mono text-lg break-all [font-variant-ligatures:none] ${entry.expired ? "text-muted" : ""}`}>
            {entry.domain}
          </p>
          <p className="mt-1 max-w-prose break-words">{entry.reason}</p>
          <p className="mt-1 text-sm text-person">
            Added by {entry.created_by}, <time dateTime={entry.created_at}>{formatTime(entry.created_at)}</time>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm sm:flex-col sm:items-end">
          <p className={`sm:text-right ${entry.expired ? "text-muted" : ""}`}>
            {entry.expired ? "Expired, no effect since " : "Trusted until "}
            <time dateTime={entry.expires_at}>{day.format(new Date(entry.expires_at))}</time>
            {left !== null && (
              <span className={`block ${left <= SOON ? "font-semibold" : "text-muted"}`}>{endsIn(left)}</span>
            )}
          </p>
          {step !== "asking" && (
            <DangerButton
              aria-label={`Remove ${entry.domain}`}
              autoFocus={step === "kept"}
              onClick={() => setStep("asking")}
            >
              Remove
            </DangerButton>
          )}
        </div>
      </div>
      {step === "asking" && (
        <div
          role="group"
          aria-label={`Confirm removing ${entry.domain}`}
          className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-3 bg-raised p-4"
        >
          <p className="min-w-60 flex-1 text-sm">
            Stop trusting <span className="font-mono break-all">{entry.domain}</span>?{" "}
            {entry.expired
              ? "It has no effect any more, so only this entry disappears."
              : "Emails examined from now on show the notices and weak findings about it again."}
          </p>
          <DangerButton confirms disabled={busy} onClick={onRemove}>
            {busy ? "Removing…" : "Remove it"}
          </DangerButton>
          <button
            type="button"
            autoFocus
            onClick={() => setStep("kept")}
            className="min-h-11 text-sm text-lens hover:underline"
          >
            Keep it
          </button>
        </div>
      )}
    </li>
  );
}

const EFFECTS = [
  {
    title: "What trust leaves out",
    items: [
      "The notice that the domain was in earlier emails, unless a person judged it suspicious or malicious",
      "Weak findings about where replies and bounces go, when they go to this domain",
      "For mail from this domain, a few weak findings about its route, but only if a DKIM signature confirms the sender",
    ],
  },
  {
    title: "What always stays",
    items: [
      "Every finding about links, files, wording and imitation",
      "Results that are already saved",
      "The need to check. Trusted accounts get stolen, so trust does not make an email safe",
    ],
  },
];

/** Said before the list, because trust is easily taken for more than it is. */
function Effects() {
  return (
    <div className="mt-10 grid gap-x-14 gap-y-8 border-t border-line pt-6 md:grid-cols-2">
      {EFFECTS.map((e) => (
        <section key={e.title}>
          <h2 className="font-semibold">{e.title}</h2>
          <ul className="mt-3 max-w-prose list-outside list-disc space-y-1.5 pl-4 text-sm text-muted marker:text-ink">
            {e.items.map((text) => (
              <li key={text}>{text}.</li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

function TrustForm() {
  const [days] = useState(() => expiryDays(new Date()));
  const [domain, setDomain] = useState("");
  const [reason, setReason] = useState("");
  const [expires, setExpires] = useState(days.suggested);
  const refresh = useRefresh();
  const say = useSay();
  const add = useMutation({
    mutationFn: () => trustDomain({ domain, reason, expires_on: expires }),
    onSuccess: () => {
      say("The domain is trusted now.");
      setDomain("");
      setReason("");
      return refresh();
    },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    add.mutate();
  };
  return (
    <form onSubmit={submit} className="sheet space-y-6 self-start p-6 sm:p-8">
      <h2 className="section-title">Trust a domain</h2>
      <Field
        label="Domain"
        required
        maxLength={200}
        autoComplete="off"
        autoCapitalize="none"
        spellCheck={false}
        value={domain}
        onChange={(e) => setDomain(e.target.value)}
        hint="For example example.com. Mail and hosting services that anyone can use are refused."
      />
      <Field
        label="Reason"
        required
        maxLength={1000}
        value={reason}
        onChange={(e) => setReason(e.target.value)}
      />
      <Field
        label="Trust ends on"
        type="date"
        required
        min={days.first}
        max={days.last}
        value={expires}
        onChange={(e) => setExpires(e.target.value)}
        hint="At most one year ahead. Results that are already saved do not change."
      />
      {add.isError && <SheetError>{add.error.message}</SheetError>}
      <SheetButton busy={add.isPending}>{add.isPending ? "Saving…" : "Trust this domain"}</SheetButton>
    </form>
  );
}
