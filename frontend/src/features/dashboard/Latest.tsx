import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { Decision } from "../../components/AnalysisRow";
import { LoadingRows } from "../../components/Loading";
import { fetchHistory } from "../../lib/api";
import { VERDICTS } from "../analysis/evidence";
import { kindLabel } from "../analysis/verdicts";
import { ago } from "./dashboard";
import { REFRESH_MS, useGlide, useNow } from "./live";

const SHOWN = 5;

/** The newest results of the period. A new one comes in at the top, and the others glide down. */
export function Latest({ query, live }: { query: string; live: boolean }) {
  const now = useNow(20_000);
  const latest = useQuery({
    queryKey: ["latest", query],
    queryFn: () => fetchHistory(`${query}&sort=newest&limit=${SHOWN}`),
    refetchInterval: live && REFRESH_MS,
    refetchOnMount: "always",
  });
  const items = latest.data?.items ?? [];
  const list = useGlide(items.map((i) => i.id).join());
  return (
    <section aria-labelledby="latest" className="min-w-0">
      <div className="flex items-baseline justify-between gap-6">
        <h2 id="latest" className="section-title">
          Latest emails
        </h2>
        <Link to={`/history?${query}`} className="inline-flex min-h-11 items-center text-sm text-lens hover:underline">
          All in History
        </Link>
      </div>
      {latest.isError && (
        <p role="alert" className="problem">
          {latest.error.message}
        </p>
      )}
      {latest.isPending && <LoadingRows text="Loading the latest emails…" />}
      <ol ref={list} className="@container relative border-t border-line">
        {items.map((item, i) => {
          const verdict = VERDICTS[item.risk_class];
          const unknown = item.risk_class === "INSUFFICIENT_EVIDENCE";
          return (
            <li
              key={item.id}
              data-id={item.id}
              className="arrive relative border-b border-line transition-colors duration-200 hover:bg-raised"
              style={{ animationDelay: `${i * 45}ms` }}
            >
              <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-5 gap-y-0.5 py-3 @lg:grid-cols-[6.5rem_minmax(0,1fr)_auto]">
                <p className="col-span-2 flex items-baseline gap-x-3 @lg:col-span-1 @lg:block">
                  <span className={`font-semibold tracking-[-0.03em] ${verdict.color} ${unknown ? "leading-tight" : "text-xl leading-tight"}`}>
                    {verdict.word}
                  </span>{" "}
                  <span className="text-[13px] text-muted tabular-nums @lg:block">{item.score} of 100</span>
                </p>
                <div className="min-w-0">
                  <Link to={`/analyses/${item.id}`} className="block truncate font-medium after:absolute after:inset-0">
                    {item.subject || item.name}
                  </Link>
                  <p className="truncate font-mono text-[13px] text-muted">{item.sender || item.name}</p>
                  {item.decision && <Decision>Decided by a person: {kindLabel(item.decision)}</Decision>}
                </div>
                <time dateTime={item.created_at} className="text-[13px] text-muted">
                  {ago(item.created_at, now)}
                </time>
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
