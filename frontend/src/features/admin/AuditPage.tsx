import { useInfiniteQuery } from "@tanstack/react-query";
import { TriangleAlert } from "lucide-react";
import { useSearchParams } from "react-router";
import { LoadingRows } from "../../components/Loading";
import { Toggles } from "../../components/list";
import { type AuditEvent, fetchAudit } from "../../lib/api";
import { KINDS, actionWords, actorWords, byDay, detail, isRefusal, ofKinds } from "./audit";

const clock = new Intl.DateTimeFormat("en-GB", { timeStyle: "medium" });
const dayName = new Intl.DateTimeFormat("en-GB", { dateStyle: "full" });
const number = (n: number) => n.toLocaleString("en");

export function AuditPage() {
  const [params, setParams] = useSearchParams();
  const log = useInfiniteQuery({
    queryKey: ["audit"],
    queryFn: ({ pageParam }) => fetchAudit(pageParam),
    initialPageParam: null as number | null,
    getNextPageParam: (page) => page.next_before,
  });
  const chosen = params.getAll("kind").filter((k) => KINDS.some((known) => known.id === k));
  const loaded = log.data?.pages.flatMap((p) => p.items) ?? [];
  const shown = ofKinds(loaded, chosen);
  const today = new Date().toDateString();
  return (
    <main className="mx-auto max-w-[1400px] px-4 pt-8 pb-24 sm:px-8">
      <h1 className="page-title">Audit log</h1>
      <p className="mt-5 max-w-2xl text-muted">
        Who did what, newest first. Entries cannot be edited or deleted from PhishGuard. They hold IDs, never addresses
        or email content.
      </p>
      {log.isPending && (
        <div className="mt-10">
          <LoadingRows text="Loading the log…" />
        </div>
      )}
      {log.isError && !log.data && (
        <p role="alert" className="mt-10 problem">
          {log.error.message}
        </p>
      )}
      {log.data && (
        <>
          <div className="mt-8">
            <Toggles
              label="Show only"
              options={KINDS}
              chosen={chosen}
              onChange={(kinds) => setParams({ kind: kinds }, { replace: true })}
            />
          </div>
          {/* The server sends the log in parts, so a filter can only know the part that is here. */}
          <p role="status" className="mt-4 text-sm text-muted">
            {chosen.length > 0 && `${number(shown.length)} of `}
            {log.hasNextPage
              ? `${chosen.length > 0 ? "the" : "The"} newest ${number(loaded.length)} entries. Older ones are not loaded yet.`
              : `${chosen.length > 0 ? "all" : "All"} ${number(loaded.length)} entries.`}
          </p>
          {shown.length === 0 && (
            <p className="mt-8 border-t border-line py-12 text-xl font-semibold">
              {loaded.length === 0 ? "Nothing has been recorded yet." : "None of the loaded entries is of this kind."}
            </p>
          )}
          {byDay(shown).map((day) => (
            <section key={day.key} aria-label={dayName.format(day.at)} className="mt-10">
              <h2 className="section-title mb-4">
                {day.key === today && "Today, "}
                {dayName.format(day.at)}
              </h2>
              <ul className="border-b border-line">
                {day.events.map((e) => (
                  <Entry key={e.id} event={e} />
                ))}
              </ul>
            </section>
          ))}
          {log.isFetchNextPageError && (
            <p role="alert" className="mt-6 problem">
              {log.error.message}
            </p>
          )}
          {log.hasNextPage && (
            <button
              type="button"
              disabled={log.isFetchingNextPage}
              onClick={() => void log.fetchNextPage()}
              className="mt-6 min-h-11 text-lens hover:underline disabled:text-muted"
            >
              {log.isFetchingNextPage ? "Loading older entries…" : "Show older entries"}
            </button>
          )}
        </>
      )}
    </main>
  );
}

function Entry({ event }: { event: AuditEvent }) {
  const refused = isRefusal(event);
  const more = detail(event);
  return (
    <li className="grid grid-cols-[5.5rem_minmax(0,1fr)] gap-x-6 gap-y-1 border-t border-line py-3 md:grid-cols-[5.5rem_13rem_minmax(0,1fr)]">
      <time dateTime={event.at} className="pt-0.5 font-mono text-sm text-muted">
        {clock.format(new Date(event.at))}
      </time>
      <span className={`break-words ${event.actor_name ? "font-medium" : "text-muted"}`}>{actorWords(event)}</span>
      <div className="col-start-2 min-w-0 md:col-start-3">
        <p className="flex items-baseline gap-2">
          {refused && <TriangleAlert size={15} aria-hidden className="shrink-0 self-center" />}
          <span>
            <span className={refused ? "font-medium" : ""}>{actionWords(event)}</span>
            {more && <span className="text-muted"> {more}</span>}
          </span>
        </p>
        {event.object_id && (
          <p className="mt-0.5 font-mono text-xs break-all text-muted">
            {event.object_type} {event.object_id}
          </p>
        )}
      </div>
    </li>
  );
}
