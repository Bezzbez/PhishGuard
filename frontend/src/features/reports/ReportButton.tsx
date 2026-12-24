import { useQuery } from "@tanstack/react-query";
import { FileDown, X } from "lucide-react";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import { Decision } from "../../components/AnalysisRow";
import { type Case, type SavedAnalysis, fetchCase } from "../../lib/api";
import type { operations } from "../../lib/api-types";
import { analysisQuery } from "../analysis/analysis-query";
import { VERDICTS } from "../analysis/evidence";
import { kindLabel } from "../analysis/verdicts";
import { STATUS_LABEL } from "../cases/cases";
import { SHOWN_EMAILS, count, findingWords } from "./report";

type Format =
  operations["get_report_api_v1_cases__case_id__report_get"]["parameters"]["query"]["format"];

const FORMATS: readonly { id: Format; label: string; use: string }[] = [
  { id: "pdf", label: "PDF", use: "to send or print" },
  { id: "html", label: "HTML", use: "to read in a browser, also without internet" },
  { id: "json", label: "JSON", use: "for other tools" },
];

/** The report of a case that is open. Viewers may use it too. */
export function CaseReport({ data }: { data: Case }) {
  return (
    <ReportButton name={`Report of case ${data.number}`}>
      <Contents data={data} />
    </ReportButton>
  );
}

/** Reports are made from cases, so an email leads to the report of a case that holds it. */
export function EmailReport({ analysis, viewer }: { analysis: SavedAnalysis; viewer: boolean }) {
  const { cases } = analysis;
  if (viewer && cases.length === 0) return null;
  return (
    <ReportButton name="Report">
      {cases.length === 0 ? (
        <div className="mt-6">
          <p className="max-w-prose">
            A report describes a case: its emails, decisions, notes and history. This email is in no case yet.
          </p>
          <a
            href="#decision"
            onClick={(event) => event.currentTarget.closest("dialog")?.close()}
            className="mt-4 inline-flex min-h-11 items-center text-lens hover:underline"
          >
            Go to “Cases” to start one with this email
          </a>
        </div>
      ) : (
        <OfOneCase cases={cases} />
      )}
    </ReportButton>
  );
}

function OfOneCase({ cases }: { cases: SavedAnalysis["cases"] }) {
  const id = useId();
  const [chosen, setChosen] = useState(cases[0]?.id ?? "");
  const found = useQuery({ queryKey: ["case", chosen], queryFn: () => fetchCase(chosen), retry: false, refetchOnMount: "always" });
  return (
    <>
      <p className="mt-4 max-w-prose text-sm text-muted">
        A report covers a whole case, not only this email.
      </p>
      {cases.length > 1 && (
        <div className="mt-4">
          <label htmlFor={id} className="block text-muted">
            Case
          </label>
          <select
            id={id}
            value={chosen}
            onChange={(event) => setChosen(event.target.value)}
            className="mt-1 h-11 w-full border border-line bg-raised px-3"
          >
            {cases.map((c) => (
              <option key={c.id} value={c.id}>
                {c.number}: {c.title}
              </option>
            ))}
          </select>
        </div>
      )}
      {found.isPending && <p role="status" className="mt-6 text-muted">Loading the case…</p>}
      {found.isError && (
        <p role="alert" className="mt-6 problem">
          {found.error.message}
        </p>
      )}
      {found.data && !found.isError && <Contents data={found.data} />}
    </>
  );
}

/** What backend/app/services/reports.py writes for this case. The server makes the file itself. */
function Contents({ data }: { data: Case }) {
  const rest = data.analyses.length - SHOWN_EMAILS;
  return (
    <>
      <p className="mt-4 text-xl font-semibold tracking-[-0.02em] break-words">{data.title}</p>
      <p className="mt-1 text-sm text-muted">
        Case {data.number}, {STATUS_LABEL[data.status]}, assigned to {data.assignee?.name ?? "nobody"}
      </p>
      <h3 className="mt-7 font-medium">In the report</h3>
      <ul className="mt-2 border-t border-line">
        <Part name={count(data.analyses.length, "email")}>
          {data.analyses.length > 0 && (
            <>
              <p className="text-sm text-muted">
                Each with its rating, findings and their evidence, links, files, sender checks, what was not checked, and
                the decisions of people with their reasons.
              </p>
              <ul className="mt-3 space-y-3">
                {data.analyses.slice(0, SHOWN_EMAILS).map((email) => (
                  <Email key={email.id} email={email} />
                ))}
              </ul>
              {rest > 0 && <p className="mt-3 text-sm text-muted">And {count(rest, "more email")}.</p>}
            </>
          )}
        </Part>
        <Part name={count(data.notes.length, "note")}>
          {data.notes.length > 0 && <p className="text-sm text-muted">In full, with author and time.</p>}
        </Part>
        <Part name="The history of the case">
          <p className="text-sm text-muted">Who opened, renamed, assigned or moved it, and which emails came and went.</p>
        </Part>
      </ul>
      <h3 className="mt-7 font-medium">Left out</h3>
      <p className="mt-1 text-sm text-muted">
        The To field, the text of the emails except the short passages that are evidence, and who can read this case.
        Evidence can still contain a recipient’s name or address. A very long report leaves out details, and then says so.
      </p>
      <p className="mt-6 border-l-2 border-ink pl-4 text-sm">
        The report quotes notes and parts of emails, so share it with care. Link addresses are changed so that nobody
        opens them by accident.
      </p>
      <ul className="mt-6 border-t border-line">
        {FORMATS.map(({ id, label, use }) => (
          <li key={id} className="border-b border-line">
            <a
              href={`/api/v1/cases/${encodeURIComponent(data.id)}/report?format=${id}`}
              download
              className="flex min-h-12 flex-wrap items-center gap-x-3 py-2 text-lens hover:underline"
            >
              Download as {label}
              <span className="text-sm text-muted">{use}</span>
            </a>
          </li>
        ))}
      </ul>
    </>
  );
}

function Part({ name, children }: { name: string; children: ReactNode }) {
  return (
    <li className="border-b border-line py-4">
      <p>{name}</p>
      {children}
    </li>
  );
}

function Email({ email }: { email: Case["analyses"][number] }) {
  // The page usually has the first results already, from the preview.
  const saved = useQuery(analysisQuery(email.id));
  const verdict = VERDICTS[email.risk_class];
  return (
    <li className="text-sm">
      <p className="break-words">
        <span className={`font-semibold ${verdict.color}`}>{verdict.word}</span>{" "}
        <span className="font-mono text-muted">{email.score}</span> {email.subject || email.name}
      </p>
      {saved.data && <p className="text-muted">{findingWords(saved.data.result.findings.map((f) => f.title))}</p>}
      {email.decision && <Decision>Decided by a person: {kindLabel(email.decision)}</Decision>}
    </li>
  );
}

function ReportButton({ name, children }: { name: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        type="button"
        aria-haspopup="dialog"
        onClick={() => setOpen(true)}
        className="inline-flex min-h-11 items-center gap-2 text-sm text-lens hover:underline"
      >
        <FileDown size={16} aria-hidden />
        Report
      </button>
      {open && (
        <ReportDialog name={name} onClose={() => setOpen(false)}>
          {children}
        </ReportDialog>
      )}
    </>
  );
}

function ReportDialog({
  name,
  onClose,
  children,
}: {
  name: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useId();
  useEffect(() => {
    if (!dialog.current?.open) dialog.current?.showModal();
  }, []);
  return (
    <dialog
      ref={dialog}
      aria-labelledby={title}
      onClose={onClose}
      onClick={(event) => event.target === event.currentTarget && event.currentTarget.close()}
      className="arrive m-0 h-dvh max-h-none w-full max-w-none overflow-y-auto border-line bg-rail text-ink backdrop:bg-black/70 sm:m-auto sm:h-fit sm:max-h-[86vh] sm:max-w-2xl sm:border"
    >
      <div className="px-5 pt-4 pb-8 sm:px-8">
        <div className="flex items-center justify-between gap-4">
          <h2 id={title} className="section-title">
            {name}
          </h2>
          <button
            type="button"
            aria-label="Close"
            // Closing it first lets the browser give the focus back to the button.
            onClick={() => dialog.current?.close()}
            className="-mr-3 grid size-11 shrink-0 place-items-center text-muted hover:text-ink"
          >
            <X size={20} aria-hidden />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
