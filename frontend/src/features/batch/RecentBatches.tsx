import { useInfiniteQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { formatTime } from "../../lib/time";
import { fetchMyBatches } from "./api";
import { emails } from "./batch";

const PAGE = 5;

/** The way back to a batch. Shows nothing until this person has submitted one. */
export function RecentBatches() {
  const found = useInfiniteQuery({
    queryKey: ["batches"],
    queryFn: ({ pageParam }) => fetchMyBatches(pageParam, PAGE),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => (pages.length * PAGE < last.total ? pages.length * PAGE : null),
    refetchOnMount: "always",
    // Ask again only while a batch is still being examined.
    refetchInterval: (query) =>
      query.state.data?.pages.some((p) => p.items.some((b) => b.finished < b.total)) ? 5000 : false,
  });
  // A new batch moves the others down, so two pages can hold the same one for a moment.
  const items = [
    ...new Map(found.data?.pages.flatMap((p) => p.items).map((b) => [b.id, b] as const)).values(),
  ];
  const problem = found.isError && (
    <p role="alert" className="mt-10 text-sm problem">
      Your earlier batches could not be loaded. {found.error.message}
    </p>
  );
  if (items.length === 0) return problem || null;
  return (
    <section aria-labelledby="recent-batches" className="mt-10">
      <h2 id="recent-batches" className="text-muted">
        Emails you submitted together:
      </h2>
      {problem}
      <ul className="mt-2 border-t border-line">
        {items.map((b) => (
          <li key={b.id} className="relative border-b border-line py-3 hover:bg-raised">
            <Link to={`/batches/${b.id}`} className="block truncate font-medium after:absolute after:inset-0">
              {b.name}
            </Link>
            <p className="text-sm text-muted">
              <time dateTime={b.created_at}>{formatTime(b.created_at)}</time>,{" "}
              {b.finished === b.total ? emails(b.total) : `${b.finished} of ${emails(b.total)} finished`}
            </p>
            {b.finished < b.total && (
              <div aria-hidden className="absolute inset-x-0 -bottom-px h-0.5">
                <div
                  className="h-full bg-ink motion-safe:transition-[width] motion-safe:duration-500"
                  style={{ width: `${(100 * b.finished) / b.total}%` }}
                />
              </div>
            )}
          </li>
        ))}
      </ul>
      {found.hasNextPage && (
        <button
          type="button"
          disabled={found.isFetchingNextPage}
          onClick={() => void found.fetchNextPage()}
          className="min-h-11 text-sm text-lens hover:underline"
        >
          Show older ones
        </button>
      )}
    </section>
  );
}
