import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useId, useState } from "react";
import { useParams } from "react-router";
import { LoadingPage } from "../../components/Loading";
import { useSay } from "../../components/messages";
import { Choice } from "../../components/Choice";
import { Sharing, usePeople } from "../../components/Sharing";
import { SheetButton } from "../../components/form";
import {
  ApiError,
  type Case,
  type CaseChange,
  type Me,
  addNote,
  changeCase,
  fetchCase,
  removeFromCase,
  share,
  unshare,
} from "../../lib/api";
import { formatTime } from "../../lib/time";
import { PreviewRows, WithPreview, usePreview } from "../analysis/preview";
import { CaseReport } from "../reports/ReportButton";
import { STATUSES, STATUS_LABEL, eventText, moveLabel } from "./cases";

export function CasePage({ me }: { me: Me }) {
  const { id = "" } = useParams();
  const client = useQueryClient();
  const found = useQuery({
    queryKey: ["case", id],
    queryFn: () => fetchCase(id),
    retry: false,
    refetchOnMount: "always",
  });
  const say = useSay();
  const preview = usePreview(found.data?.analyses ?? []);
  // Every change reloads the case, also after a refusal: a colleague may have changed it.
  const act = useMutation({
    mutationFn: (run: () => Promise<void>) => run(),
    onSettled: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: ["case", id] }),
        client.invalidateQueries({ queryKey: ["analysis"] }),
      ]),
  });
  if (found.isPending) return <LoadingPage text="Loading the case…" />;
  if (!found.data || (found.error instanceof ApiError && found.error.status === 404)) {
    return (
      <main className="mx-auto max-w-[1400px] px-4 py-14 sm:px-8">
        <h1 className="page-title">This case cannot be shown.</h1>
        <p role="alert" className="mt-4 text-muted">
          {found.error?.message}
        </p>
      </main>
    );
  }
  const data = found.data;
  const viewer = me.role === "viewer";
  const editable = !viewer && data.status !== "CLOSED";
  const change = (body: CaseChange) => act.mutate(() => changeCase(id, body));
  return (
    <WithPreview preview={preview} beside={false}>
      <main className="mx-auto max-w-[1400px] px-4 pt-8 pb-24 sm:px-8">
        <div className="flex flex-wrap items-center justify-between gap-x-6">
          <p className="font-mono text-muted">Case {data.number}</p>
          <CaseReport data={data} />
        </div>
        <Title data={data} editable={editable} busy={act.isPending} onSave={(title) => change({ title })} />
        <Track data={data} busy={act.isPending} onMove={(status) => change({ status })} />
        {act.isError && (
          <p role="alert" className="mt-6 problem">
            {act.error.message}
          </p>
        )}
        <div className="mt-14 grid grid-cols-1 gap-x-16 gap-y-14 lg:grid-cols-[minmax(0,1fr)_22rem]">
          <div className="space-y-14">
            <section aria-label="Emails in this case">
              <h2 className="text-2xl font-semibold tracking-[-0.025em]">
                {data.analysis_count === 1 ? "1 email" : `${data.analysis_count} emails`}
              </h2>
              {data.analyses.length > 0 ? (
                <div className="mt-4">
                  <PreviewRows
                    preview={preview}
                    label="Emails"
                    extra={(item) =>
                      editable && (
                        <button
                          type="button"
                          disabled={act.isPending}
                          onClick={() =>
                            act.mutate(() => removeFromCase(id, item.id), {
                              onSuccess: () => say(`“${item.subject || item.name}” is no longer in this case.`),
                            })
                          }
                          aria-label={`Remove “${item.subject || item.name}” from the case`}
                          className="min-h-9 text-sm text-lens hover:underline"
                        >
                          Remove from the case
                        </button>
                      )
                    }
                  />
                </div>
              ) : (
                <p className="mt-3 text-muted">
                  {editable
                    ? "To add one, open an examined email and choose this case under “Cases”."
                    : "There is no email in this case."}
                </p>
              )}
            </section>
            <Notes
              data={data}
              editable={editable}
              busy={act.isPending}
              onAdd={(text, done) => act.mutate(() => addNote(id, text), { onSuccess: done })}
            />
          </div>
          <div className="space-y-12">
            <Assignee
              data={data}
              editable={editable}
              busy={act.isPending}
              onChange={(assignee_id) => change({ assignee_id })}
            />
            {!viewer && (
              <Sharing
                title="Shared with"
                explanation="Viewers you add can read the whole case: its emails, notes and history."
                readers={data.shared_with}
                busy={act.isPending}
                onShare={(user) => act.mutate(() => share("cases", id, user))}
                onStop={(user) => act.mutate(() => unshare("cases", id, user))}
              />
            )}
            <History data={data} />
          </div>
        </div>
      </main>
    </WithPreview>
  );
}

function Title({
  data,
  editable,
  busy,
  onSave,
}: {
  data: Case;
  editable: boolean;
  busy: boolean;
  onSave: (title: string) => void;
}) {
  const [text, setText] = useState<string | null>(null);
  const id = useId();
  if (text !== null && editable) {
    return (
      <form
        onSubmit={(event) => {
          event.preventDefault();
          onSave(text);
          setText(null);
        }}
        className="sheet mt-3 flex flex-wrap items-center gap-x-5 px-4 sm:px-6"
      >
        <label htmlFor={id} className="sr-only">
          Title of the case
        </label>
        <input
          id={id}
          autoFocus
          required
          maxLength={200}
          value={text}
          onChange={(e) => setText(e.target.value)}
          className="h-16 min-w-0 flex-1 basis-64 bg-transparent text-2xl font-semibold tracking-[-0.03em]"
        />
        <button type="submit" disabled={busy} className="min-h-11 font-semibold">
          Save
        </button>
        <button type="button" onClick={() => setText(null)} className="min-h-11">
          Cancel
        </button>
      </form>
    );
  }
  return (
    <div className="mt-2 flex flex-wrap items-baseline gap-x-6">
      <h1 className="min-w-0 page-title break-words">
        {data.title}
      </h1>
      {editable && (
        <button type="button" onClick={() => setText(data.title)} className="min-h-11 text-sm text-lens hover:underline">
          Change the title
        </button>
      )}
    </div>
  );
}

/** The four stages on one line, drawn like the score ruler. */
function Track({
  data,
  busy,
  onMove,
}: {
  data: Case;
  busy: boolean;
  onMove: (status: Case["status"]) => void;
}) {
  const now = STATUSES.indexOf(data.status);
  return (
    <section aria-label="Status" className="mt-10">
      <ol className="grid grid-cols-4 gap-1">
        {STATUSES.map((status, i) => (
          <li key={status} aria-current={i === now ? "step" : undefined}>
            <div className={`h-2 ${i <= now ? "bg-ink" : "bg-line"}`} />
            <span className={`mt-2 block text-sm ${i === now ? "font-semibold text-ink" : "text-muted"}`}>
              {STATUS_LABEL[status]}
            </span>
          </li>
        ))}
      </ol>
      {data.next_statuses.length > 0 && (
        <div className="mt-5 flex flex-wrap items-center gap-x-6 gap-y-2">
          {data.next_statuses.map((status, i) => (
            <button
              key={status}
              type="button"
              disabled={busy}
              onClick={() => onMove(status)}
              className={
                i === 0
                  ? "min-h-11 bg-lens px-4 text-sm font-semibold text-bench hover:bg-ink disabled:opacity-60"
                  : "min-h-11 text-sm text-lens hover:underline"
              }
            >
              {moveLabel(data.status, status)}
            </button>
          ))}
          <p className="basis-full text-sm text-muted">
            {data.status === "CLOSED"
              ? `The case is read-only. Its analyses are deleted once they are older than ${data.retention_days} days.`
              : `While the case is open, its analyses are kept. After closing, they are deleted once they are older than ${data.retention_days} days.`}
          </p>
        </div>
      )}
    </section>
  );
}

function Assignee({
  data,
  editable,
  busy,
  onChange,
}: {
  data: Case;
  editable: boolean;
  busy: boolean;
  onChange: (id: string | null) => void;
}) {
  const id = useId();
  return (
    <section aria-labelledby={`${id}-title`}>
      <h2 id={`${id}-title`} className="text-2xl font-semibold tracking-[-0.025em]">
        Assigned to
      </h2>
      {editable ? (
        <AssigneeSelect labelledBy={`${id}-title`} data={data} busy={busy} onChange={onChange} />
      ) : (
        <p className="mt-3">{data.assignee?.name ?? "Nobody"}</p>
      )}
    </section>
  );
}

function AssigneeSelect({
  labelledBy,
  data,
  busy,
  onChange,
}: {
  labelledBy: string;
  data: Case;
  busy: boolean;
  onChange: (id: string | null) => void;
}) {
  const people = usePeople();
  const able = people.data?.filter((p) => p.role !== "viewer") ?? [];
  // Someone who left keeps the case until it is given to another person.
  const gone = data.assignee && !able.some((p) => p.id === data.assignee?.id) ? data.assignee : null;
  return (
    <>
      <Choice
        aria-labelledby={labelledBy}
        value={data.assignee?.id ?? ""}
        busy={busy}
        locked={!people.data}
        save={(chosen) => {
          const name = able.find((p) => p.id === chosen)?.name;
          return { text: name ? `Assign to ${name}` : "Assign to nobody" };
        }}
        onSave={(chosen) => onChange(chosen || null)}
        className="my-3 w-full"
      >
        <option value="">Nobody</option>
        {gone && <option value={gone.id}>{gone.name}</option>}
        {able.map((p) => (
          <option key={p.id} value={p.id}>
            {p.name}
          </option>
        ))}
      </Choice>
      {gone && people.data && (
        <p className="mt-2 text-sm text-medium">{gone.name} can no longer work on cases.</p>
      )}
    </>
  );
}

function Notes({
  data,
  editable,
  busy,
  onAdd,
}: {
  data: Case;
  editable: boolean;
  busy: boolean;
  onAdd: (text: string, done: () => void) => void;
}) {
  const [text, setText] = useState("");
  const id = useId();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onAdd(text, () => setText(""));
  };
  return (
    <section aria-label="Notes">
      <h2 className="text-2xl font-semibold tracking-[-0.025em]">Notes</h2>
      {data.notes.length > 0 ? (
        <ol className="mt-4 border-t border-line">
          {data.notes.map((note) => (
            <li key={note.id} className="border-b border-line py-5">
              <p className="max-w-prose break-words whitespace-pre-wrap">{note.text}</p>
              <p className="mt-2 text-sm text-muted">
                {note.author}, <time dateTime={note.created_at}>{formatTime(note.created_at)}</time>
              </p>
            </li>
          ))}
        </ol>
      ) : (
        <p className="mt-3 text-muted">Nobody has written a note.</p>
      )}
      {editable && (
        <form onSubmit={submit} className="sheet mt-6 p-5 sm:p-6">
          <label htmlFor={id} className="font-medium">
            Add a note
          </label>
          <textarea
            id={id}
            required
            maxLength={5000}
            rows={4}
            value={text}
            onChange={(e) => setText(e.target.value)}
            aria-describedby={`${id}-hint`}
            className="mt-2 block w-full resize-y border-b-2 border-sheet-ink bg-transparent text-base outline-offset-2"
          />
          <p id={`${id}-hint`} className="mt-2 mb-5 text-sm text-sheet-muted">
            Notes cannot be edited or deleted later.
          </p>
          <SheetButton busy={busy}>Add the note</SheetButton>
        </form>
      )}
    </section>
  );
}

function History({ data }: { data: Case }) {
  return (
    <section aria-label="History of the case">
      <h2 className="text-2xl font-semibold tracking-[-0.025em]">What happened</h2>
      <ol className="mt-4 border-t border-line">
        {data.events.map((event) => (
          <li key={event.id} className="border-b border-line py-3 text-sm">
            <span className="font-medium">{event.actor ?? "PhishGuard"}</span> {eventText(event)}
            <time dateTime={event.at} className="block text-muted">
              {formatTime(event.at)}
            </time>
          </li>
        ))}
      </ol>
      {data.events.length >= 200 && (
        <p className="mt-3 text-sm text-muted">Only the last 200 changes are shown.</p>
      )}
    </section>
  );
}
