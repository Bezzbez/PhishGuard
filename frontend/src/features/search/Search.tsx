import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowRight, Search as Lens, X } from "lucide-react";
import { type KeyboardEvent, type ReactNode, useEffect, useId, useRef, useState } from "react";
import { useNavigate } from "react-router";
import type { Role } from "../../app/pages";
import { fetchCases, fetchHistory } from "../../lib/api";
import { formatTime } from "../../lib/time";
import { VERDICTS } from "../analysis/evidence";
import { STATUS_LABEL } from "../cases/cases";
import { type Entry, SHOWN, around, isSearchable, sectionsOf, summaryOf } from "./entries";

const PAUSE_MS = 200;
const isMac = /Mac|iPhone|iPad/.test(navigator.userAgent);

/** The button in the top bar, and Ctrl K on every page. */
export function Search({ role }: { role: Role }) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const press = (event: globalThis.KeyboardEvent) => {
      const command = isMac ? event.metaKey : event.ctrlKey;
      if (!command || event.altKey || event.shiftKey || event.key.toLowerCase() !== "k") return;
      // Browsers use the same keys for their address bar.
      event.preventDefault();
      setOpen(true);
    };
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  }, []);
  return (
    <>
      <button
        type="button"
        aria-label="Search"
        aria-keyshortcuts={isMac ? "Meta+K" : "Control+K"}
        onClick={() => setOpen(true)}
        className="flex h-11 min-w-11 items-center justify-center gap-3 text-sm text-muted transition-colors duration-200 hover:text-ink sm:h-9 sm:w-56 sm:justify-start sm:border sm:border-line sm:px-3 sm:hover:border-muted"
      >
        <Lens size={16} aria-hidden className="shrink-0" />
        <span aria-hidden className="hidden sm:block">Search</span>
        <kbd aria-hidden className="ml-auto hidden font-mono text-xs sm:block pointer-coarse:hidden">
          {isMac ? "⌘ K" : "Ctrl K"}
        </kbd>
      </button>
      {open && <SearchDialog role={role} onClose={() => setOpen(false)} />}
    </>
  );
}

/** The typed text once the person pauses. */
function usePaused(text: string): string {
  const [paused, setPaused] = useState(text);
  useEffect(() => {
    const timer = setTimeout(() => setPaused(text), PAUSE_MS);
    return () => clearTimeout(timer);
  }, [text]);
  return paused;
}

function SearchDialog({ role, onClose }: { role: Role; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [typed, setTyped] = useState("");
  const text = typed.trim();
  const asked = usePaused(text);
  const id = useId();
  const navigate = useNavigate();
  useEffect(() => {
    if (!dialog.current?.open) dialog.current?.showModal();
  }, []);

  const enabled = isSearchable(asked);
  const query = new URLSearchParams({ q: asked, limit: String(SHOWN) }).toString();
  // The server leaves out what this person may not see. Nothing typed here is stored.
  const options = { enabled, placeholderData: keepPreviousData, staleTime: 10_000, gcTime: 60_000 };
  const emails = useQuery({ queryKey: ["search", "emails", query], queryFn: ({ signal }) => fetchHistory(query, signal), ...options });
  const cases = useQuery({ queryKey: ["search", "cases", query], queryFn: ({ signal }) => fetchCases(query, signal), ...options });

  const searching = isSearchable(text);
  const sections = sectionsOf(text, role, searching ? emails.data : undefined, searching ? cases.data : undefined);
  const entries = sections.flatMap((s) => s.entries);
  const settled = searching && asked === text && !emails.isFetching && !cases.isFetching;
  const problem = searching ? (emails.error ?? cases.error) : null;

  // The choice stays on its entry while results arrive around it.
  const [chosen, setChosen] = useState<string | null>(null);
  const active = entries.find((e) => e.id === chosen) ?? entries[0];
  const choose = (entry: Entry | undefined) => {
    if (!entry) return;
    setChosen(entry.id);
    document.getElementById(`${id}-${entry.id}`)?.scrollIntoView({ block: "nearest" });
  };
  const go = (entry: Entry | undefined) => {
    if (!entry) return;
    dialog.current?.close();
    window.scrollTo(0, 0);
    void navigate(entry.to);
  };
  const steer = (event: KeyboardEvent) => {
    // Letters that are still being composed belong to the text.
    if (event.nativeEvent.isComposing) return;
    const at = active ? entries.indexOf(active) : -1;
    if (event.key === "ArrowDown") choose(entries[(at + 1) % entries.length]);
    else if (event.key === "ArrowUp") choose(entries[(at - 1 + entries.length) % entries.length]);
    // Before the answer is there, Enter would open an entry of the text before.
    else if (event.key === "Enter") {
      if (!searching || settled || active?.id === chosen) go(active);
    } else return;
    event.preventDefault();
  };

  return (
    <dialog
      ref={dialog}
      aria-label="Search"
      onClose={onClose}
      onClick={(event) => event.target === event.currentTarget && event.currentTarget.close()}
      className="arrive mx-auto mt-0 h-dvh max-h-none w-full max-w-none overflow-hidden border-line bg-rail text-ink backdrop:bg-black/70 sm:mt-[12vh] sm:h-fit sm:max-w-2xl sm:border"
    >
      <div className="flex h-full flex-col sm:h-auto sm:max-h-[70vh]">
        <div className="sheet flex items-center gap-3 pr-1 pl-4">
          <Lens size={20} aria-hidden className="shrink-0 text-sheet-muted" />
          <input
            type="text"
            role="combobox"
            aria-label="Search emails, cases and pages"
            aria-expanded={entries.length > 0}
            aria-controls={`${id}-list`}
            aria-activedescendant={active ? `${id}-${active.id}` : undefined}
            aria-autocomplete="list"
            autoComplete="off"
            spellCheck={false}
            maxLength={200}
            value={typed}
            placeholder="Subject, sender, domain, case"
            onChange={(event) => {
              setTyped(event.target.value);
              setChosen(null);
            }}
            onKeyDown={steer}
            className="h-14 min-w-0 flex-1 bg-transparent text-lg outline-none placeholder:text-sheet-muted"
          />
          <button
            type="button"
            aria-label="Close the search"
            onClick={() => dialog.current?.close()}
            className="grid size-11 shrink-0 place-items-center text-sheet-muted hover:text-sheet-ink"
          >
            <X size={18} aria-hidden />
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto pb-2">
          <p role="status" className="sr-only">
            {settled && emails.data && cases.data ? summaryOf(emails.data, cases.data) : ""}
          </p>
          {problem && (
            <p role="alert" className="problem m-4">
              {problem.message}
            </p>
          )}
          {!searching && (
            <p className="px-4 pt-4 text-sm text-muted">
              Finds emails by subject, sender, file name or link domain, and cases by title or number. The text of
              emails is not searched.
            </p>
          )}
          {settled && !problem && entries.length === 0 && (
            <div className="px-4 py-8">
              <p className="text-lg font-semibold tracking-[-0.02em]">Nothing matches “{text}”.</p>
              <p className="mt-1 text-sm text-muted">The text of emails is not searched.</p>
            </div>
          )}
          {searching && !settled && entries.length === 0 && !problem && (
            <p className="late px-4 pt-4 text-sm text-muted">Searching…</p>
          )}
          <div id={`${id}-list`} role="listbox" aria-label="Results" className={searching && !settled ? "opacity-60 transition-opacity delay-200" : ""}>
            {sections.map((section) => (
              <div key={section.title} role="group" aria-label={section.title}>
                <p aria-hidden className="px-4 pt-4 pb-1 text-[12.5px] text-muted">
                  {section.title}
                </p>
                {section.entries.map((entry) => (
                  <div
                    key={entry.id}
                    id={`${id}-${entry.id}`}
                    role="option"
                    aria-selected={entry === active}
                    // The focus stays in the text field.
                    onPointerDown={(event) => event.preventDefault()}
                    onPointerMove={() => entry !== active && setChosen(entry.id)}
                    onClick={() => go(entry)}
                    className="flex min-h-12 cursor-pointer items-center gap-4 px-4 py-2 aria-selected:bg-raised aria-selected:shadow-[inset_3px_0_0_var(--color-ink)]"
                  >
                    <Row entry={entry} text={text} />
                  </div>
                ))}
              </div>
            ))}
          </div>
        </div>
        <p aria-hidden className="border-t border-line px-4 py-2.5 text-[13px] text-muted pointer-coarse:hidden">
          Arrow keys choose, Enter opens, Esc closes.
        </p>
      </div>
    </dialog>
  );
}

function Row({ entry, text }: { entry: Entry; text: string }) {
  switch (entry.kind) {
    case "email": {
      const { item } = entry;
      const verdict = VERDICTS[item.risk_class];
      return (
        <>
          <span className={`w-19 shrink-0 text-sm leading-tight font-semibold ${verdict.color}`}>{verdict.word}</span>
          <span className="min-w-0 flex-1">
            <span className="block truncate font-medium">
              <Marked text={item.subject || item.name} wanted={text} />
            </span>
            <span className="block truncate font-mono text-[13px] text-muted">
              <Marked text={item.sender || item.name} wanted={text} />
            </span>
          </span>
          <Side>{formatTime(item.created_at)}</Side>
        </>
      );
    }
    case "case":
      return (
        <>
          <span className="w-19 shrink-0 font-mono text-muted">
            <span className="sr-only">Case </span>
            {entry.item.number}
          </span>
          <span className="min-w-0 flex-1 truncate font-medium">
            <Marked text={entry.item.title} wanted={text} />
          </span>
          <Side>{STATUS_LABEL[entry.item.status]}</Side>
        </>
      );
    case "page":
      return (
        <>
          <entry.page.Icon size={17} aria-hidden className="shrink-0 text-muted" />
          <span className="flex-1">
            <Marked text={entry.page.label} wanted={text} />
          </span>
        </>
      );
    case "all":
      return (
        <span className="flex items-center gap-2 text-sm text-lens">
          {entry.text}
          <ArrowRight size={15} aria-hidden />
        </span>
      );
  }
}

const Side = ({ children }: { children: ReactNode }) => (
  <span className="hidden shrink-0 text-[13px] text-muted sm:block">{children}</span>
);

/** Shows why an entry matches. An underline, because colors stand for ratings. */
function Marked({ text, wanted }: { text: string; wanted: string }) {
  const [before, match, after] = around(text, wanted);
  return (
    <>
      {before}
      {match && <mark className="bg-transparent text-ink underline decoration-lens decoration-2 underline-offset-4">{match}</mark>}
      {after}
    </>
  );
}
