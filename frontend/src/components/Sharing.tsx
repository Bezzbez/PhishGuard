import { useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";
import { type Person, fetchPeople } from "../lib/api";

export const usePeople = () =>
  useQuery({ queryKey: ["people"], queryFn: fetchPeople, staleTime: 60_000 });

/** Who may read something, besides analysts and administrators. */
export function Sharing({
  title,
  explanation,
  readers,
  busy,
  onShare,
  onStop,
}: {
  title: string;
  explanation: string;
  readers: readonly Person[];
  busy: boolean;
  onShare: (userId: string) => void;
  onStop: (userId: string) => void;
}) {
  const id = useId();
  const people = usePeople();
  const [chosen, setChosen] = useState("");
  const viewers = people.data?.filter((p) => p.role === "viewer") ?? [];
  const free = viewers.filter((v) => !readers.some((r) => r.id === v.id));
  return (
    <section aria-labelledby={`${id}-title`}>
      <h2 id={`${id}-title`} className="text-2xl font-semibold tracking-[-0.025em]">
        {title}
      </h2>
      <p className="mt-2 text-sm text-muted">{explanation}</p>
      {readers.length > 0 && (
        <ul className="mt-3 border-t border-line">
          {readers.map((r) => (
            <li key={r.id} className="flex items-center justify-between gap-4 border-b border-line">
              <span className="min-w-0 break-words">{r.name}</span>
              <button
                type="button"
                disabled={busy}
                onClick={() => onStop(r.id)}
                aria-label={`Stop sharing with ${r.name}`}
                className="min-h-11 shrink-0 text-sm text-lens hover:underline"
              >
                Stop sharing
              </button>
            </li>
          ))}
        </ul>
      )}
      {people.isError && (
        <p role="alert" className="mt-3 text-sm problem">
          {people.error.message}
        </p>
      )}
      {people.data && free.length === 0 && (
        <p className="mt-3 text-sm text-muted">
          {viewers.length === 0
            ? "There is no viewer account yet. An administrator can add one."
            : "Every viewer can read it."}
        </p>
      )}
      {free.length > 0 && (
        <div className="mt-3 flex gap-3">
          <label htmlFor={id} className="sr-only">
            Viewer to share with
          </label>
          <select
            id={id}
            value={chosen}
            onChange={(e) => setChosen(e.target.value)}
            className="h-11 min-w-0 flex-1 border border-line bg-raised px-3"
          >
            <option value="">Choose a viewer</option>
            {free.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name}
              </option>
            ))}
          </select>
          <button
            type="button"
            disabled={busy || !chosen}
            onClick={() => {
              onShare(chosen);
              setChosen("");
            }}
            className="min-h-11 border border-lens px-4 text-sm font-semibold text-lens hover:bg-lens hover:text-bench disabled:border-line disabled:bg-transparent disabled:text-muted"
          >
            Share
          </button>
        </div>
      )}
    </section>
  );
}
