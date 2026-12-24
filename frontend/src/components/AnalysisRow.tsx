import { UserCheck } from "lucide-react";
import type { ComponentPropsWithoutRef, ReactNode } from "react";
import { Link } from "react-router";
import { VERDICTS } from "../features/analysis/evidence";
import { kindLabel } from "../features/analysis/verdicts";
import type { AnalysisItem } from "../lib/api";
import { formatTime } from "../lib/time";

/** One analysis in a list. The link covers the whole row. */
export function AnalysisRow({
  item,
  link,
  current = false,
  arrives = false,
  children,
}: {
  item: AnalysisItem;
  link?: Omit<ComponentPropsWithoutRef<typeof Link>, "to">;
  /** Its preview is open. */
  current?: boolean;
  /** Part of a list that grows while somebody watches. */
  arrives?: boolean;
  children?: ReactNode;
}) {
  const verdict = VERDICTS[item.risk_class];
  const unknown = item.risk_class === "INSUFFICIENT_EVIDENCE";
  return (
    <li
      data-id={item.id}
      className={`${arrives ? "arrive" : ""} @container relative border-b border-line hover:bg-raised ${current ? "-ml-4 bg-raised pl-4 shadow-[inset_3px_0_0_var(--color-ink)]" : ""}`}
    >
      <div className="grid gap-x-6 gap-y-1 py-4 @lg:grid-cols-[7rem_minmax(0,1fr)] @lg:items-center @3xl:grid-cols-[8rem_minmax(0,1fr)_auto]">
        <p className="flex items-baseline gap-x-3 @lg:block">
          <span className={`font-semibold tracking-[-0.03em] ${verdict.color} ${unknown ? "leading-tight" : "text-2xl leading-none"}`}>
            {verdict.word}
          </span>
          <span className="text-[13px] text-muted @lg:mt-1 @lg:block">
            <span className="sr-only">Score </span>
            {item.score} of 100
          </span>
        </p>
        <div className="min-w-0">
          <Link
            {...link}
            to={`/analyses/${item.id}`}
            aria-current={current || undefined}
            className="block truncate text-base font-medium after:absolute after:inset-0"
          >
            {item.subject || item.name}
          </Link>
          <p className="truncate font-mono text-[13px] text-muted">{item.sender || item.name}</p>
          {item.decision && <Decision>Decided by a person: {kindLabel(item.decision)}</Decision>}
        </div>
        <p className="text-[13px] text-muted @lg:col-start-2 @3xl:col-start-auto @3xl:text-right">
          <time dateTime={item.created_at}>{formatTime(item.created_at)}</time>
          <span className="@3xl:block"> by {item.submitted_by}</span>
        </p>
      </div>
      {/* Above the link that covers the row, so buttons in here can be pressed. */}
      {children && <div className="relative pb-4 @lg:ml-34 @3xl:ml-38">{children}</div>}
    </li>
  );
}

/** Violet is only for what a person decided. */
export function Decision({ children }: { children: ReactNode }) {
  return (
    <p className="mt-1 flex items-center gap-2 text-sm font-medium text-person">
      <UserCheck size={15} aria-hidden className="shrink-0" />
      <span className="min-w-0">{children}</span>
    </p>
  );
}
