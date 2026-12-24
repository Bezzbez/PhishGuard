import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useId, useState } from "react";
import { Link, useNavigate } from "react-router";
import { Sharing } from "../../components/Sharing";
import { useSay } from "../../components/messages";
import { SheetButton } from "../../components/form";
import {
  type SavedAnalysis,
  type VerdictKind,
  addToCase,
  addVerdict,
  createCase,
  fetchCases,
  share,
  unshare,
} from "../../lib/api";
import { formatTime } from "../../lib/time";
import { STATUS_LABEL } from "../cases/cases";
import { KINDS, kindLabel } from "./verdicts";

/** What people decided about this email, and who else works with it. */
export function Casework({ analysis, viewer }: { analysis: SavedAnalysis; viewer: boolean }) {
  const { id } = analysis;
  const client = useQueryClient();
  const say = useSay();
  const act = useMutation({
    mutationFn: (run: () => Promise<void>) => run(),
    onSettled: () => client.invalidateQueries({ queryKey: ["analysis", id] }),
  });
  return (
    <section id="decision" aria-label="Decision" className="mt-16 scroll-mt-8 border-t border-line pt-12">
      <h2 className="text-4xl font-semibold tracking-[-0.04em] sm:text-5xl">
        {viewer ? "What analysts decided" : "Your decision"}
      </h2>
      {act.isError && (
        <p role="alert" className="mt-6 problem">
          {act.error.message}
        </p>
      )}
      <div className="mt-8 grid grid-cols-1 gap-x-16 gap-y-12 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div>
          {!viewer && (
            <VerdictForm
              busy={act.isPending}
              onSave={(kind, reason, done) =>
                act.mutate(() => addVerdict(id, { kind, reason }), {
                  onSuccess: () => {
                    done();
                    say(`Your decision is saved: ${kindLabel(kind)}.`);
                  },
                })
              }
            />
          )}
          {analysis.verdicts.length > 0 ? (
            <ol aria-label="Verdicts of analysts" className={`border-t border-line ${viewer ? "" : "mt-8"}`}>
              {analysis.verdicts.map((v) => (
                <li key={v.id} className="border-b border-l-2 border-b-line border-l-person py-4 pl-4">
                  <p className="text-xl font-semibold tracking-[-0.025em] text-person">{kindLabel(v.kind)}</p>
                  <p className="mt-1 max-w-prose break-words whitespace-pre-wrap">{v.reason}</p>
                  <p className="mt-1 text-sm text-muted">
                    {v.author}, <time dateTime={v.created_at}>{formatTime(v.created_at)}</time>
                  </p>
                </li>
              ))}
            </ol>
          ) : (
            viewer && <p className="text-muted">No analyst has recorded a verdict yet.</p>
          )}
        </div>
        <div className="space-y-12">
          <Cases
            analysis={analysis}
            viewer={viewer}
            busy={act.isPending}
            onAdd={(caseId) => act.mutate(() => addToCase(caseId, id), { onSuccess: () => say("The email was added to the case.") })}
          />
          {!viewer && (
            <Sharing
              title="Shared with"
              explanation="Viewers you add can read this result. Viewers of a case can read every email in it."
              readers={analysis.shared_with}
              busy={act.isPending}
              onShare={(user) => act.mutate(() => share("analyses", id, user))}
              onStop={(user) => act.mutate(() => unshare("analyses", id, user))}
            />
          )}
        </div>
      </div>
    </section>
  );
}

function VerdictForm({
  busy,
  onSave,
}: {
  busy: boolean;
  onSave: (kind: VerdictKind, reason: string, done: () => void) => void;
}) {
  const id = useId();
  const [kind, setKind] = useState<VerdictKind | null>(null);
  const [reason, setReason] = useState("");
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!kind) return;
    onSave(kind, reason, () => {
      setKind(null);
      setReason("");
    });
  };
  return (
    <form onSubmit={submit} className="sheet p-6 sm:p-8">
      <fieldset>
        <legend className="text-lg font-semibold">What is this email?</legend>
        <div className="mt-2">
          {KINDS.map((k) => (
            <label key={k.id} className="flex min-h-11 items-center gap-3">
              <input
                type="radio"
                name={`${id}-kind`}
                required
                checked={kind === k.id}
                onChange={() => setKind(k.id)}
                className="size-5 shrink-0 accent-sheet-ink"
              />
              <span>
                <span className="font-medium">{k.label}</span>{" "}
                <span className="text-sm text-sheet-muted">{k.hint}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      <label htmlFor={`${id}-reason`} className="mt-5 block font-medium">
        Why?
      </label>
      <textarea
        id={`${id}-reason`}
        required
        maxLength={5000}
        rows={3}
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        aria-describedby={`${id}-hint`}
        className="mt-1 block w-full resize-y border-b-2 border-sheet-ink bg-transparent text-base outline-offset-2"
      />
      <p id={`${id}-hint`} className="mt-2 mb-5 text-sm text-sheet-muted">
        Your verdict is saved beside the result and never changes it. You can add a new one later.
      </p>
      <SheetButton busy={busy}>Save the verdict</SheetButton>
    </form>
  );
}

function Cases({
  analysis,
  viewer,
  busy,
  onAdd,
}: {
  analysis: SavedAnalysis;
  viewer: boolean;
  busy: boolean;
  onAdd: (caseId: string) => void;
}) {
  const id = useId();
  if (viewer && analysis.cases.length === 0) return null;
  return (
    <section aria-labelledby={id}>
      <h2 id={id} className="text-2xl font-semibold tracking-[-0.025em]">
        Cases
      </h2>
      {analysis.cases.length > 0 ? (
        <ul className="mt-3 border-t border-line">
          {analysis.cases.map((c) => (
            <li key={c.id} className="border-b border-line">
              <Link to={`/cases/${c.id}`} className="block py-3 text-lens hover:underline">
                <span className="font-mono">{c.number}</span> {c.title}
              </Link>
              <p className="-mt-2 pb-3 text-sm text-muted">{STATUS_LABEL[c.status]}</p>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-sm text-muted">This email is not part of a case.</p>
      )}
      {!viewer && <AddToCase analysis={analysis} busy={busy} onAdd={onAdd} />}
    </section>
  );
}

const OPEN = "status=NEW&status=UNDER_REVIEW&status=REVIEWED&limit=100";

function AddToCase({
  analysis,
  busy,
  onAdd,
}: {
  analysis: SavedAnalysis;
  busy: boolean;
  onAdd: (caseId: string) => void;
}) {
  const id = useId();
  const client = useQueryClient();
  const navigate = useNavigate();
  const [chosen, setChosen] = useState("");
  const open = useQuery({
    queryKey: ["cases", OPEN],
    queryFn: () => fetchCases(OPEN),
    refetchOnMount: "always",
  });
  const start = useMutation({
    mutationFn: () =>
      createCase((analysis.result.email.subject.trim() || analysis.name).slice(0, 200), [analysis.id]),
    onSuccess: (caseId) => {
      void client.invalidateQueries({ queryKey: ["analysis", analysis.id] });
      return navigate(`/cases/${caseId}`);
    },
  });
  const free = open.data?.items.filter((c) => !analysis.cases.some((a) => a.id === c.id)) ?? [];
  const problem = start.error ?? open.error;
  return (
    <div className="mt-3 space-y-3">
      {free.length > 0 && (
        <div className="flex gap-3">
          <label htmlFor={id} className="sr-only">
            Open case to add this email to
          </label>
          <select
            id={id}
            value={chosen}
            onChange={(e) => setChosen(e.target.value)}
            className="h-11 min-w-0 flex-1 border border-line bg-raised px-3"
          >
            <option value="">Choose an open case</option>
            {free.map((c) => (
              <option key={c.id} value={c.id}>
                {c.number} {c.title}
              </option>
            ))}
          </select>
          <button
            type="button"
            disabled={busy || !chosen}
            onClick={() => {
              onAdd(chosen);
              setChosen("");
            }}
            className="min-h-11 border border-lens px-4 text-sm font-semibold text-lens hover:bg-lens hover:text-bench disabled:border-line disabled:bg-transparent disabled:text-muted"
          >
            Add
          </button>
        </div>
      )}
      {open.data && open.data.total > 100 && (
        <p className="text-sm text-muted">Only the 100 cases that changed last are listed.</p>
      )}
      {problem && (
        <p role="alert" className="text-sm problem">
          {problem.message}
        </p>
      )}
      <button
        type="button"
        disabled={start.isPending}
        onClick={() => start.mutate()}
        className="min-h-11 text-sm text-lens hover:underline"
      >
        Start a new case with this email
      </button>
    </div>
  );
}
