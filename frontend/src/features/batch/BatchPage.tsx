import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { LoadingPage } from "../../components/Loading";
import { Field, SheetButton, SheetError } from "../../components/form";
import { ApiError, createCase } from "../../lib/api";
import { formatTime } from "../../lib/time";
import { VERDICTS } from "../analysis/evidence";
import { type Preview, PreviewRows, WithPreview, usePreview } from "../analysis/preview";
import { fillOf } from "../dashboard/dashboard";
import { useCount } from "../dashboard/live";
import { type Batch, type BatchLine, batchExportUrl, fetchBatch } from "./api";
import { type BatchResult, DANGER, emails, resultsOf } from "./batch";
import { type Uploads, retryUploads, useUploads } from "./uploads";

const isOpen = (line: BatchLine) =>
  line.state === "expected" || line.state === "queued" || line.state === "running";
const notReceived = (line: BatchLine) => line.state === "expected" || line.state === "missing";

export function BatchPage() {
  const { id = "" } = useParams();
  // A new batch starts with an empty selection.
  return <Loaded key={id} id={id} />;
}

function Loaded({ id }: { id: string }) {
  const client = useQueryClient();
  const uploads = useUploads(id);
  const sending = uploads.pending.size > 0;
  const batch = useQuery({
    queryKey: ["batch", id],
    queryFn: () => fetchBatch(id),
    retry: false,
    refetchOnMount: "always",
    // Ask again only while something can still change.
    refetchInterval: (query) =>
      sending || query.state.data?.items.some(isOpen) ? 1000 : false,
  });
  useEffect(() => {
    if (!sending) void client.invalidateQueries({ queryKey: ["batch", id] });
  }, [client, id, sending]);

  if (batch.isPending) return <LoadingPage text="Loading the batch…" />;
  if (!batch.data || (batch.error instanceof ApiError && batch.error.status === 404)) {
    return (
      <main className="mx-auto max-w-[1400px] px-4 py-14 sm:px-8">
        <h1 className="page-title">This batch cannot be shown.</h1>
        <p role="alert" className="mt-4 text-muted">
          {batch.error?.message}
        </p>
      </main>
    );
  }
  return <Shown batch={batch.data} uploads={uploads} problem={batch.error?.message ?? null} />;
}

function Shown({ batch, uploads, problem }: { batch: Batch; uploads: Uploads; problem: string | null }) {
  const results = useMemo(() => resultsOf(batch.items), [batch.items]);
  const preview = usePreview(results.map((r) => r.analysis));
  // An upload that failed in this tab is not on its way, whatever the server still expects.
  const coming = (l: BatchLine) => isOpen(l) && !(notReceived(l) && uploads.failed.has(l.position));
  const rest = batch.items.filter((l) => !l.analysis);
  return (
    <WithPreview preview={preview} beside>
      <main className="mx-auto w-full max-w-[1400px] px-4 pt-8 pb-24 sm:px-8">
        <h1 className="page-title break-words">
          {batch.name}
        </h1>
        <p className="mt-2 text-sm text-muted">
          {emails(batch.items.length)}, submitted by {batch.submitted_by},{" "}
          <time dateTime={batch.created_at}>{formatTime(batch.created_at)}</time>
        </p>
        {problem && (
          <p role="alert" className="mt-6 problem">
            This page may be out of date. {problem}
          </p>
        )}
        <div className="mt-8 grid gap-x-14 gap-y-8 md:grid-cols-[auto_minmax(0,1fr)]">
          {results.length > 0 && <Headline results={results} />}
          <Progress batch={batch} uploads={uploads} />
        </div>
        <div className="mt-14 space-y-14">
          {results.length > 0 && <Results results={results} preview={preview} />}
          <Lines title="Still to come" lines={rest.filter(coming)} uploads={uploads} />
          <Lines title="Without a result" lines={rest.filter((l) => !coming(l))} uploads={uploads} />
          {results.length === 0 && !rest.some(coming) && (
            <p className="text-sm text-muted">
              This batch holds no result, so it is deleted a day after the upload.
            </p>
          )}
        </div>
      </main>
    </WithPreview>
  );
}

const isFlagged = ({ analysis }: BatchResult) =>
  analysis.risk_class === "CRITICAL" || analysis.risk_class === "HIGH";

function Headline({ results }: { results: readonly BatchResult[] }) {
  const flagged = results.filter(isFlagged).length;
  const shown = useCount(flagged);
  return (
    <div className="max-w-xs">
      <p className="-ml-1 text-8xl leading-[0.85] font-bold tracking-[-0.065em] tabular-nums">
        <span aria-hidden>{shown}</span>
        <span className="sr-only">{flagged}</span>
      </p>
      <p className="mt-4 text-balance text-lg leading-tight font-semibold tracking-[-0.02em]">
        of {emails(results.length)} examined {results.length === 1 || flagged === 1 ? "is" : "are"} rated High or
        Critical.
      </p>
    </div>
  );
}

function Progress({ batch, uploads }: { batch: Batch; uploads: Uploads }) {
  const { items } = batch;
  const finished = items.filter((l) => !isOpen(l) && l.state !== "missing").length;
  // What this tab knows about an upload is newer than what the server can tell.
  const sending = items.filter((l) => notReceived(l) && uploads.pending.has(l.position)).length;
  const failed = items.filter((l) => notReceived(l) && uploads.failed.has(l.position));
  const missing = items.filter(
    (l) => l.state === "missing" && !uploads.pending.has(l.position) && !uploads.failed.has(l.position),
  ).length;
  const reasons = [...new Set(failed.map((l) => uploads.failed.get(l.position)))].join(" ");
  const working = sending > 0 || items.some((l) => isOpen(l) && !uploads.failed.has(l.position));
  return (
    <section aria-label="Progress" className="min-w-0">
      <p className="text-sm text-muted">Every line is one email, in the order you sent them. Its height is the score.</p>
      <Strip items={items} />
      <div
        role="progressbar"
        aria-label="Emails finished"
        aria-valuemin={0}
        aria-valuemax={items.length}
        aria-valuenow={finished}
        className="h-1 bg-line"
      >
        <div
          className="h-full bg-ink motion-safe:transition-[width] motion-safe:duration-500"
          style={{ width: `${(100 * finished) / items.length}%` }}
        />
      </div>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-x-8">
        <p className="min-h-11 content-center font-medium tabular-nums">
          {finished} of {items.length} finished
        </p>
        {!working && finished > 0 && (
          <a
            href={batchExportUrl(batch.id)}
            download
            className="flex min-h-11 items-center text-sm text-lens hover:underline"
          >
            Download the summary as CSV
          </a>
        )}
      </div>
      <p role="status" className="text-sm text-muted">
        {sending > 0
          ? "Files are being sent. Keep this tab open until they have all arrived."
          : working
            ? "The emails are being examined. You can leave this page and come back."
            : finished === items.length
              ? "Every email is finished."
              : ""}
      </p>
      {failed.length > 0 && (
        <div className="mt-4 bg-raised p-4">
          <p role="alert" className="problem">
            {failed.length === 1 ? "1 file was not sent." : `${failed.length} files were not sent.`} {reasons}
          </p>
          <button
            type="button"
            onClick={() => retryUploads(batch.id)}
            className="mt-2 min-h-11 border border-lens px-4 text-sm font-semibold text-lens hover:bg-lens hover:text-bench"
          >
            Send again
          </button>
        </div>
      )}
      {missing > 0 && (
        <p role="alert" className="problem mt-4">
          {emails(missing)} never arrived, probably because the page was closed during the upload.
          They were not examined. Submit them again.
        </p>
      )}
    </section>
  );
}

/** The whole batch at a glance. The lists below say the same in words. */
function Strip({ items }: { items: readonly BatchLine[] }) {
  const thin = items.length > 40;
  return (
    <div aria-hidden className="mt-4 mb-6 flex h-28 items-end border-b border-line">
      {items.map(({ position, state, analysis }) => {
        if (!analysis) {
          const open = state === "expected" || state === "queued" || state === "running";
          return (
            <div key={position} className="flex max-w-16 flex-1 justify-center">
              <div className={`h-1.5 ${thin ? "w-0.5" : "w-1"} ${open ? "bg-low/40" : "bg-ink"} ${state === "running" ? "beat" : ""}`} />
            </div>
          );
        }
        const grave = analysis.risk_class === "CRITICAL";
        const unknown = analysis.risk_class === "INSUFFICIENT_EVIDENCE";
        const width = unknown ? (thin ? "w-[3px]" : "w-2") : thin ? (grave ? "w-[2.5px]" : "w-0.5") : grave ? "w-[5px]" : "w-1";
        return (
          <div key={position} className="flex h-full max-w-16 flex-1 items-end justify-center">
            <div
              className={`grow-y relative ${fillOf(analysis.risk_class)} ${width}`}
              style={{ height: `max(${unknown ? 16 : 6}px, ${analysis.score}%)` }}
            >
              {grave && (
                <div className={`absolute -top-px left-1/2 -translate-x-1/2 bg-chart-critical ${thin ? "size-[4.5px]" : "size-[9px]"}`} />
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function Results({ results, preview }: { results: readonly BatchResult[]; preview: Preview }) {
  const [chosen, setChosen] = useState<ReadonlySet<string>>(new Set());
  const selected = results.map((r) => r.analysis.id).filter((id) => chosen.has(id));
  const dangerous = results.filter(isFlagged).map((r) => r.analysis.id);
  const names = new Map(results.map((r) => [r.analysis.id, r.names]));
  const toggle = (id: string) => {
    const next = new Set(chosen);
    if (!next.delete(id)) next.add(id);
    setChosen(next);
  };
  return (
    <section aria-label="Results">
      <h2 className="section-title">Results</h2>
      <Counts results={results} />
      <div className="flex min-h-11 flex-wrap items-center gap-x-6 text-sm text-lens">
        {dangerous.length > 0 && (
          <button
            type="button"
            onClick={() => setChosen(new Set([...chosen, ...dangerous]))}
            className="min-h-11 hover:underline"
          >
            Select Critical and High
          </button>
        )}
        {selected.length > 0 ? (
          <button type="button" onClick={() => setChosen(new Set())} className="min-h-11 hover:underline">
            Clear the selection
          </button>
        ) : (
          <p className="text-muted">To open a case, select the emails that belong together.</p>
        )}
      </div>
      <PreviewRows
        preview={preview}
        label="Examined emails"
        growing
        extra={({ id }) => {
          const files = names.get(id) ?? [];
          return (
            <label className="flex min-h-9 w-fit max-w-full items-center gap-3 text-sm text-muted">
              <input
                type="checkbox"
                checked={chosen.has(id)}
                onChange={() => toggle(id)}
                className="size-6 shrink-0 accent-lens"
              />
              <span className="min-w-0 break-words">
                <span className="sr-only">Select </span>
                {files.join(", ")}
                {files.length > 1 && " (equal files, examined once)"}
              </span>
            </label>
          );
        }}
      />
      {selected.length > 0 && <NewCase selected={selected} />}
    </section>
  );
}

function Lines({ title, lines, uploads }: { title: string; lines: BatchLine[]; uploads: Uploads }) {
  if (lines.length === 0) return null;
  return (
    <section aria-label={title}>
      <h2 className="section-title">{title}</h2>
      <ul className="mt-4 border-t border-line">
        {lines.map((line) => (
          <li
            key={line.position}
            className="grid gap-x-8 gap-y-1 border-b border-line py-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]"
          >
            <span className="min-w-0 font-mono text-sm break-words">{line.name}</span>
            <State line={line} uploads={uploads} />
          </li>
        ))}
      </ul>
    </section>
  );
}

function Counts({ results }: { results: readonly BatchResult[] }) {
  const counts = DANGER.map((risk) => ({
    risk,
    count: results.filter((r) => r.analysis.risk_class === risk).length,
  })).filter((c) => c.count > 0);
  return (
    <ul aria-label="Verdicts" className="mt-3 flex flex-wrap gap-x-6 gap-y-1">
      {counts.map(({ risk, count }) => (
        <li key={risk}>
          <span className="font-semibold">{count}</span>{" "}
          <span className={VERDICTS[risk].color}>{VERDICTS[risk].word}</span>
        </li>
      ))}
    </ul>
  );
}

function State({ line, uploads }: { line: BatchLine; uploads: Uploads }) {
  const waiting = notReceived(line);
  if (waiting && uploads.pending.has(line.position)) return <span className="text-sm text-muted">Being sent</span>;
  if (waiting && uploads.failed.has(line.position)) return <span className="problem text-sm">Not sent</span>;
  switch (line.state) {
    case "expected":
      return <span className="text-sm text-muted">Not received yet</span>;
    case "missing":
      return <span className="text-sm font-medium">Never arrived. Not examined.</span>;
    case "queued":
      return <span className="text-sm text-muted">Waiting for its turn</span>;
    case "running":
      return <span className="text-sm text-muted">Being examined</span>;
    case "deleted":
      return <span className="text-sm text-muted">The analysis was deleted.</span>;
    default:
      return <span className="problem min-w-0 text-sm">{line.error ?? "Not analyzed."}</span>;
  }
}

function NewCase({ selected }: { selected: string[] }) {
  const [title, setTitle] = useState("");
  const navigate = useNavigate();
  const client = useQueryClient();
  const add = useMutation({
    mutationFn: () => createCase(title, selected),
    onSuccess: (id) => {
      void client.invalidateQueries({ queryKey: ["cases"] });
      void client.invalidateQueries({ queryKey: ["analysis"] });
      window.scrollTo(0, 0);
      void navigate(`/cases/${id}`);
    },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    add.mutate();
  };
  // The form covers the end of the list, so a row that gets the focus must stop above it.
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => {
    const page = document.documentElement;
    page.style.scrollPaddingBottom = `${(form.current?.offsetHeight ?? 0) + 8}px`;
    return () => {
      page.style.scrollPaddingBottom = "";
    };
  }, []);
  return (
    <form
      ref={form}
      onSubmit={submit}
      aria-label="Open a case"
      className="sheet arrive sticky bottom-0 z-10 mt-6 grid items-end gap-x-8 gap-y-3 px-4 py-4 sm:grid-cols-[minmax(0,1fr)_auto] sm:px-6"
    >
      <h2 className="text-lg font-semibold tracking-[-0.02em] sm:col-span-2">
        Open a case with {emails(selected.length)}
      </h2>
      <Field label="Title" required maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />
      <SheetButton busy={add.isPending}>Open the case</SheetButton>
      {add.isError && (
        <div className="sm:col-span-2">
          <SheetError>{add.error.message}</SheetError>
        </div>
      )}
    </form>
  );
}
