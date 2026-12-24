import { ArrowRight } from "lucide-react";
import { type DragEvent, type FormEvent, useEffect, useId, useRef, useState } from "react";
import { useReducedMotion } from "../../components/motion";
import { Disclosure } from "../../components/ui";
import type { AnalysisRequest } from "../../lib/api";
import { RetentionNote } from "./RetentionNote";
import { Scanning, usePreparedScan } from "./Scanning";
import { RecentBatches } from "../batch/RecentBatches";
import { isCsv } from "../batch/batch";

type Mode = "file" | "source" | "text";
const MODES: { id: Mode; label: string }[] = [
  { id: "file", label: "Email file" },
  { id: "source", label: "Email source" },
  { id: "text", label: "Plain text" },
];

const loaders = import.meta.glob<string>("../../../../samples/{phishing,legitimate}/*.eml", {
  query: "?raw",
  import: "default",
});
const SAMPLES = [
  { name: "credential-paypal.eml", label: "A fake PayPal alert" },
  { name: "invoice-double-extension.eml", label: "An invoice with a program attached" },
  { name: "french-parcel.eml", label: "A French parcel scam" },
  { name: "qr-code.eml", label: "A QR code that hides a link" },
  { name: "newsletter.eml", label: "An ordinary newsletter" },
];

export function Intake({
  onSubmit,
  onSeveral,
  busy,
  several,
  error,
}: {
  onSubmit: (request: AnalysisRequest) => void;
  /** Several files, or one CSV file of emails. */
  onSeveral: (files: readonly File[]) => void;
  busy: string | null;
  several: boolean;
  error: string | null;
}) {
  const [mode, setMode] = useState<Mode>("file");
  const [text, setText] = useState("");
  const [over, setOver] = useState(false);
  const [folder, setFolder] = useState(false);
  const id = useId();
  usePreparedScan();

  const sendFiles = (files: readonly File[]) => {
    const [first] = files;
    setFolder(false);
    if (!first || busy) return;
    if (files.length > 1 || isCsv(first)) onSeveral(files);
    else onSubmit({ name: first.name, data: first, inputType: "email" });
  };
  const drop = (event: DragEvent) => {
    event.preventDefault();
    setOver(false);
    // A browser hands over a folder as a file that cannot be read.
    if ([...event.dataTransfer.items].some((i) => i.webkitGetAsEntry()?.isDirectory)) {
      setFolder(true);
      return;
    }
    sendFiles([...event.dataTransfer.files]);
  };
  const sendText = (event: FormEvent) => {
    event.preventDefault();
    if (!text.trim() || busy) return;
    onSubmit({
      name: mode === "source" ? "Pasted email source" : "Pasted text",
      data: new Blob([text]),
      inputType: mode === "source" ? "email" : "text",
    });
  };
  const openSample = async (name: string) => {
    const path = Object.keys(loaders).find((p) => p.endsWith(`/${name}`));
    const raw = path && (await loaders[path]?.());
    if (raw) onSubmit({ name: `Sample: ${name}`, data: new Blob([raw]), inputType: "email" });
  };

  return (
    <main
      className="mx-auto grid max-w-[1400px] gap-x-16 gap-y-10 px-4 pt-10 pb-12 sm:px-8 lg:min-h-[calc(100vh-3.3rem)] lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:grid-rows-[auto_1fr] lg:pt-14"
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false);
      }}
      onDrop={drop}
    >
      <div>
        <h1 className="page-title">
          Put the email on the table.
        </h1>
        <p className="mt-6 max-w-md text-lg text-muted">
          PhishGuard marks every suspicious word, link and file, and shows how each one adds to the
          verdict.
        </p>
        <p className="mt-4 max-w-md text-muted">
          Links are never visited. Attached files are never opened, except to look for QR codes in
          images. <RetentionNote />
        </p>
      </div>

      <div className="flex flex-col lg:row-span-2">
        <div role="group" aria-label="What do you have?" className="flex gap-1">
          {MODES.map((m) => (
            <button
              key={m.id}
              type="button"
              aria-pressed={mode === m.id}
              onClick={() => setMode(m.id)}
              className="min-h-11 px-3 text-sm text-muted hover:text-ink aria-pressed:bg-sheet aria-pressed:font-medium aria-pressed:text-sheet-ink sm:px-5"
            >
              {m.label}
            </button>
          ))}
        </div>

        <div className={`sheet relative flex min-h-96 flex-1 flex-col ${over ? "outline-4 outline-lens" : ""}`}>
          {mode === "file" ? (
            <label
              htmlFor={`${id}-file`}
              className="flex flex-1 flex-col justify-between p-6 focus-within:outline-3 focus-within:outline-lens sm:p-10"
            >
              <span className="text-4xl font-semibold tracking-[-0.04em] sm:text-5xl">
                {over ? "Let go to examine it" : "Drop .eml or .msg files here"}
              </span>
              <span className="mt-10 block">
                <span className="inline-block bg-sheet-ink px-5 py-3 font-medium text-sheet">
                  Choose files
                </span>
                <span className="mt-4 block text-sm text-sheet-muted">
                  Up to 100 files of 25 MB each, or one .csv file. In Outlook or Gmail, use “Download” or “Save as”. Prefer .eml when you can choose: it is the original.
                </span>
              </span>
              <input
                id={`${id}-file`}
                type="file"
                multiple
                accept=".eml,.msg,.csv,message/rfc822,application/vnd.ms-outlook,text/csv"
                className="sr-only"
                disabled={busy !== null}
                onChange={(e) => {
                  sendFiles([...(e.target.files ?? [])]);
                  e.target.value = "";
                }}
              />
            </label>
          ) : (
            <form onSubmit={sendText} className="flex flex-1 flex-col p-6 sm:p-10">
              <label htmlFor={`${id}-text`} className="text-sheet-muted">
                {mode === "source"
                  ? "Paste the full source, including the headers"
                  : "Paste the message. Only its wording and links can be checked."}
              </label>
              <textarea
                id={`${id}-text`}
                value={text}
                onChange={(e) => setText(e.target.value)}
                spellCheck={false}
                className="my-4 min-h-52 flex-1 resize-y border-y border-sheet-line bg-transparent py-3 font-mono text-base outline-offset-4 sm:text-sm"
              />
              <button
                type="submit"
                disabled={!text.trim() || busy !== null}
                className="min-h-11 self-start bg-sheet-ink px-5 font-medium text-sheet disabled:opacity-50"
              >
                Examine it
              </button>
            </form>
          )}
          {busy && (
            <Reading what={busy} several={several} />
          )}
        </div>

        {(folder || error) && (
          <p role="alert" className="mt-4 problem">
            <strong className="font-semibold">Not analyzed. </strong>
            {folder ? "A folder cannot be read. Open it and choose the files inside." : error}
          </p>
        )}
        {mode === "file" && (
          <div className="mt-4">
            <CsvHelp />
          </div>
        )}
      </div>

      <div className="self-end">
        <h2 className="text-muted">No email at hand? Examine an invented one:</h2>
        <ul className="mt-2 border-t border-line">
          {SAMPLES.map((s) => (
            <li key={s.name} className="border-b border-line">
              <button
                type="button"
                disabled={busy !== null}
                onClick={() => void openSample(s.name)}
                className="flex min-h-12 w-full items-center justify-between gap-4 text-left text-lg font-medium hover:text-lens"
              >
                {s.label}
                <ArrowRight size={18} aria-hidden className="shrink-0 text-lens" />
              </button>
            </li>
          ))}
        </ul>
        <RecentBatches />
      </div>
    </main>
  );
}

function CsvHelp() {
  const code = "font-mono text-[13px] text-ink";
  return (
    <Disclosure title="A CSV of emails" summary="How the file must look">
      <div className="max-w-prose space-y-3 text-sm text-muted">
        <p>
          Save it as UTF-8, with commas or semicolons between the columns. The first row holds the
          column names, and each other row is one email, up to 100. Use one of these two forms:
        </p>
        <ul className="space-y-2">
          <li>
            <code className={code}>source</code>: the full source of each email, with its headers.
            Everything is checked, as with an .eml file.
          </li>
          <li>
            <code className={code}>subject, sender, body</code>: only the wording and the links are
            checked, because the headers and files are missing. The sender is shown but not
            checked. Only <code className={code}>body</code> is required.
          </li>
        </ul>
        <p>
          You can add a <code className={code}>name</code> column to recognize the emails later.
          Other columns are refused. If one row is damaged, nothing from the file is examined.
        </p>
      </div>
    </Disclosure>
  );
}

/** The sheet goes dark while its email is examined. The result brings the light back. */
function Reading({ what, several }: { what: string; several: boolean }) {
  const panel = useRef<HTMLDivElement>(null);
  const reduced = useReducedMotion();
  // On a phone, the examples are far below the sheet.
  useEffect(() => {
    panel.current?.scrollIntoView({ block: "nearest", behavior: reduced ? "auto" : "smooth" });
  }, [reduced]);
  return (
    <div ref={panel} className="late absolute inset-0 flex scroll-my-4 flex-col border border-line bg-bench text-ink">
      <Scanning />
      <div className="px-6 pb-6 sm:px-10 sm:pb-9">
        <p role="status" className="text-2xl font-semibold tracking-[-0.03em] sm:text-3xl">
          {several ? "Reading the emails…" : "Reading the email…"}
        </p>
        <p className="mt-1.5 truncate font-mono text-sm text-muted">{what}</p>
        <SlowNote />
      </div>
    </div>
  );
}

function SlowNote() {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), 10_000);
    return () => clearTimeout(timer);
  }, []);
  return (
    <p role="status" className="mt-3 text-muted empty:hidden">
      {slow &&
        "This takes longer than usual. You can leave this page: the result will be in the history."}
    </p>
  );
}
