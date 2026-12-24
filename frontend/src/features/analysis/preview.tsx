import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, X } from "lucide-react";
import { type KeyboardEvent, type MouseEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { AnalysisRow, Decision } from "../../components/AnalysisRow";
import { Loading } from "../../components/Loading";
import type { AnalysisItem } from "../../lib/api";
import { useMedia } from "../../lib/media";
import { formatTime } from "../../lib/time";
import { useGlide } from "../dashboard/live";
import { analysisQuery } from "./analysis-query";
import { VERDICTS, numberFindings } from "./evidence";
import { Specimen } from "./Specimen";
import { Strongest } from "./Strongest";
import { kindLabel } from "./verdicts";

const STEPS: Record<string, number> = { ArrowDown: 1, j: 1, ArrowUp: -1, k: -1 };

const linkId = (id: string) => `email-${id}`;
const focusRow = (id: string) => {
  const row = document.getElementById(linkId(id));
  row?.focus({ preventScroll: true });
  row?.closest("li")?.scrollIntoView({ block: "nearest" });
};

export type Preview = ReturnType<typeof usePreview>;

/** Which email of a list is open beside it. It lives in the address, so Back and reload keep it. */
export function usePreview(items: readonly AnalysisItem[]) {
  const [params, setParams] = useSearchParams();
  const openId = params.get("open");
  const [last, setLast] = useState<string | null>(null);
  const at = items.findIndex((i) => i.id === openId);
  // One row is reached with Tab, and the arrow keys go on from there.
  const start = items.find((i) => i.id === (openId ?? last)) ?? items[0];
  // The keyboard goes on from the email that was open.
  // A filter or another page of the list closes the preview too, but there the focus stays where it is.
  const others = new URLSearchParams(params);
  others.delete("open");
  const rest = others.toString();
  const before = useRef({ openId, rest });
  useEffect(() => {
    const { openId: opened, rest: list } = before.current;
    if (opened && !openId && list === rest) focusRow(opened);
    before.current = { openId, rest };
  }, [openId, rest]);
  const show = (id: string | null) => {
    if (id) setLast(id);
    const next = new URLSearchParams(params);
    if (id) next.set("open", id);
    else next.delete("open");
    // Back leaves the preview at once, not email by email.
    setParams(next, { replace: openId !== null, preventScrollReset: true });
  };
  return {
    items,
    openId,
    at,
    start,
    show,
    setLast,
    close: () => show(null),
    /** To the email before or after the open one. */
    move: (step: number) => {
      const next = items[at + step];
      if (at >= 0 && next) show(next.id);
    },
  };
}

export function PreviewRows({
  preview,
  label,
  faded = false,
  growing = false,
  extra,
}: {
  preview: Preview;
  label: string;
  faded?: boolean;
  /** New emails appear while somebody watches, and the others make room. */
  growing?: boolean;
  extra?: (item: AnalysisItem) => ReactNode;
}) {
  const { items, openId, start, show, setLast, close } = preview;
  const list = useGlide(growing ? items.map((i) => i.id).join() : "");
  const steer = (event: KeyboardEvent) => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const from = items.findIndex((i) => linkId(i.id) === (event.target as Element).id);
    if (from < 0) return;
    const step = STEPS[event.key];
    if (event.key === "Escape" && openId) {
      close();
    } else {
      const to = step !== undefined ? from + step : event.key === "Home" ? 0 : event.key === "End" ? items.length - 1 : null;
      const next = to === null ? undefined : items[to];
      if (to === null) return;
      if (next) {
        setLast(next.id);
        focusRow(next.id);
        if (openId) show(next.id);
      }
    }
    event.preventDefault();
  };
  const pick = (event: MouseEvent, id: string) => {
    // A new tab or window opens the result itself, and so does the second click.
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0 || openId === id) return;
    event.preventDefault();
    show(id);
  };
  return (
    <>
      <p id="row-keys" className="pb-2 text-[13px] text-muted pointer-coarse:hidden">
        Arrow keys move between emails. Enter opens the preview, and again the full result. Esc closes it.
      </p>
      <ol
        ref={list}
        aria-label={label}
        aria-describedby="row-keys"
        onKeyDown={steer}
        className={`border-t border-line ${faded ? "opacity-50" : ""}`}
      >
        {items.map((item) => (
          <AnalysisRow
            key={item.id}
            item={item}
            current={item.id === openId}
            arrives={growing}
            link={{
              id: linkId(item.id),
              tabIndex: item === start ? 0 : -1,
              onFocus: () => setLast(item.id),
              onClick: (event) => pick(event, item.id),
            }}
          >
            {extra?.(item)}
          </AnalysisRow>
        ))}
      </ol>
    </>
  );
}

/** Puts the open email beside the page, or over it when there is no room. */
export function WithPreview({ preview, beside, children }: { preview: Preview; beside: boolean; children: ReactNode }) {
  const roomy = useMedia("(min-width: 80rem)") && beside;
  const { openId } = preview;
  // One wrapper in every state, so that the page keeps its focus and typed text.
  return (
    <div className={openId && roomy ? "grid grid-cols-[minmax(0,1fr)_30rem]" : undefined}>
      {children}
      {openId && !roomy && <Over preview={preview} id={openId} />}
      {openId && roomy && (
        <aside aria-label="Preview" className="border-l border-line bg-rail">
          {/* The top bar is above it until the page scrolls, so its buttons need that much room. */}
          <div className="sticky top-0 h-[calc(100dvh-3.25rem)] overflow-y-auto">
            <Panel id={openId} preview={preview} />
          </div>
        </aside>
      )}
    </div>
  );
}

function Over({ preview, id }: { preview: Preview; id: string }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (!dialog.current?.open) dialog.current?.showModal();
  }, []);
  const steer = (event: KeyboardEvent) => {
    // The arrow keys scroll the email here.
    const step = event.key === "j" || event.key === "k" ? STEPS[event.key] : undefined;
    if (step !== undefined && !event.ctrlKey && !event.metaKey && !event.altKey) preview.move(step);
  };
  return (
    <dialog
      ref={dialog}
      aria-label="Preview"
      onKeyDown={steer}
      onCancel={(event) => {
        event.preventDefault();
        preview.close();
      }}
      onClick={(event) => event.target === event.currentTarget && preview.close()}
      className="mr-0 ml-auto h-dvh max-h-none w-full max-w-xl overflow-y-auto border-l border-line bg-rail text-ink backdrop:bg-black/70"
    >
      <Panel id={id} preview={preview} />
    </dialog>
  );
}

function Panel({ id, preview }: { id: string; preview: Preview }) {
  const { items, at, move, close } = preview;
  const item = items[at];
  const client = useQueryClient();
  const saved = useQuery(analysisQuery(id));
  const following = items[at + 1]?.id;
  const ready = saved.data !== undefined;
  // The next email is probably the next question.
  useEffect(() => {
    if (ready && following) void client.prefetchQuery(analysisQuery(following));
  }, [client, ready, following]);

  const result = saved.data?.result;
  const findings = result ? numberFindings(result) : [];
  const [picked, setPicked] = useState<{ id: string; rule: string | null }>({ id, rule: null });
  const active = picked.id === id ? picked.rule : null;
  const setActive = (rule: string | null) => setPicked({ id, rule });
  const top = useRef<HTMLDivElement>(null);
  useEffect(() => {
    top.current?.parentElement?.scrollTo(0, 0);
  }, [id]);
  const risk = result?.risk_class ?? item?.risk_class;
  const score = result?.score ?? item?.score;
  const verdict = risk && VERDICTS[risk];
  const decision = saved.data?.verdicts[0];
  const place = at >= 0 ? `${at + 1} of ${items.length} on this page` : "Not on this page of the list";
  const step = "grid size-11 place-items-center text-muted hover:text-ink disabled:opacity-40";
  return (
    <div ref={top} className="flex min-h-full flex-col px-5 pt-2 sm:px-6">
      <div className="flex items-center justify-between">
        <h2 className="text-sm text-muted">Preview, {place}</h2>
        <button type="button" aria-label="Close the preview" onClick={close} className={`${step} -mr-3`}>
          <X size={18} aria-hidden />
        </button>
      </div>
      <p role="status" className="sr-only">
        {result && verdict
          ? `${verdict.word}, ${result.score} of 100. ${findings[0] ? `Strongest finding: ${findings[0].title}.` : "No findings."}`
          : ""}
      </p>
      {verdict && (
        <p className="mt-1 flex flex-wrap items-baseline justify-between gap-x-4">
          <span className={`font-bold tracking-[-0.05em] ${verdict.color} ${risk === "INSUFFICIENT_EVIDENCE" ? "text-3xl" : "text-6xl leading-none"}`}>
            {verdict.word}
          </span>
          <span className="text-sm text-muted">{score} of 100</span>
        </p>
      )}
      {risk === "LOW" && <p className="mt-3 border-l-4 border-ink pl-3 text-sm">{VERDICTS.LOW.advice}</p>}
      {saved.isError && (
        <p role="alert" className="problem mt-5">
          {saved.error.message}
        </p>
      )}
      {saved.isPending && (
        <Loading text="Loading the preview…">
          <div className="mt-6 h-28 bg-raised" />
          <div className="mt-6 h-80 bg-raised" />
        </Loading>
      )}
      {saved.data && result && (
        <>
          {decision && (
            <div className="mt-4">
              <Decision>
                Decided by {decision.author}: {kindLabel(decision.kind)}
              </Decision>
            </div>
          )}
          <Strongest findings={findings} active={active} onSelect={setActive} />
          <div className="mt-6">
            <Specimen compact result={result} findings={findings} active={active} onSelect={setActive} />
          </div>
          <p className="mt-4 mb-8 text-[13px] text-muted">
            Examined by {saved.data.submitted_by},{" "}
            <time dateTime={saved.data.created_at}>{formatTime(saved.data.created_at)}</time>
            {saved.data.cases.length > 0 && `. In case ${saved.data.cases.map((c) => c.number).join(", ")}`}
          </p>
        </>
      )}
      <div className="sticky bottom-0 -mx-5 mt-auto flex items-center gap-1 border-t border-line bg-rail px-5 py-3 sm:-mx-6 sm:px-6">
        <Link
          to={`/analyses/${id}`}
          className="mr-auto flex min-h-11 items-center bg-lens px-4 text-sm font-semibold text-bench hover:bg-ink"
        >
          Open the result
        </Link>
        <button type="button" aria-label="Previous email" disabled={at <= 0} onClick={() => move(-1)} className={step}>
          <ArrowUp size={18} aria-hidden />
        </button>
        <button
          type="button"
          aria-label="Next email"
          disabled={at < 0 || at >= items.length - 1}
          onClick={() => move(1)}
          className={step}
        >
          <ArrowDown size={18} aria-hidden />
        </button>
      </div>
    </div>
  );
}
