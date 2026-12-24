import { type KeyboardEvent, type PointerEvent, type ReactNode, useState } from "react";
import { Link, useNavigate } from "react-router";
import type { RiskClass } from "../../lib/api";
import { VERDICTS } from "../analysis/evidence";
import type { ChartColumn, Stats } from "./api";
import {
  type DrawnLine,
  STACK,
  fillOf,
  axisName,
  columnName,
  countOf,
  historyLink,
  labelled,
  linesOf,
  scale,
  totalOf,
} from "./dashboard";
import { useWidth } from "./live";

const STEPS: Record<string, number> = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 };
/** From this width on, the score limits have room for their names. */
const ROOMY = 480;

/**
 * Emails over time: one line per email while they fit, and one bar per day, week or month otherwise.
 * The pointer or the arrow keys choose a column, and the note names its numbers.
 */
export function VolumeChart({ stats, children }: { stats: Stats; children: ReactNode }) {
  const { columns, unit } = stats;
  const [box, width] = useWidth<HTMLDivElement>();
  const lines = linesOf(stats.emails, columns, width - (width < ROOMY ? 28 : 120));
  const gutter = width < ROOMY ? "mr-7" : lines ? "mr-30" : "mr-10";
  // One verdict to follow over time, or all of them.
  const [followed, setFollowed] = useState<RiskClass | null>(null);
  const present = STACK.filter((s) => countOf(stats.counts, s.risk) > 0);
  const only = present.some((s) => s.risk === followed) ? followed : null;
  const shown = only ? STACK.filter((s) => s.risk === only) : STACK;
  const heightOf = (c: ChartColumn) => shown.reduce((sum, s) => sum + countOf(c.counts, s.risk), 0);
  const [chosen, setChosen] = useState<number | null>(null);
  const navigate = useNavigate();
  const { top, ticks } = scale(Math.max(...columns.map(heightOf)));
  const last = columns.length - 1;
  // The number of columns changes with the period.
  const at = chosen === null ? null : Math.min(chosen, last);
  const current = at === null ? undefined : columns[at];

  const follow = (event: PointerEvent<HTMLDivElement>) => {
    const area = event.currentTarget.getBoundingClientRect();
    const share = (event.clientX - area.left) / area.width;
    setChosen(Math.max(0, Math.min(last, Math.floor(share * columns.length))));
  };
  const open = (column: ChartColumn | undefined) => {
    if (column && heightOf(column) > 0) {
      void navigate(historyLink(column.first_day, column.last_day, only ? [only] : []));
    }
  };
  const steer = (event: KeyboardEvent) => {
    const from = at ?? last;
    const step = STEPS[event.key];
    if (step !== undefined) setChosen(Math.max(0, Math.min(last, from + step)));
    else if (event.key === "Home") setChosen(0);
    else if (event.key === "End") setChosen(last);
    else if (event.key === "Enter") open(columns[from]);
    else if (event.key === "Escape") setChosen(null);
    else return;
    event.preventDefault();
  };
  const spoken = columns[at ?? last];
  const { medium, high, critical } = stats.thresholds;
  const rules = lines
    ? [
        { at: medium, name: "Medium from " },
        { at: high, name: "High from " },
        { at: critical, name: "Critical from " },
      ]
    : ticks.filter((t) => t > 0).map((t) => ({ at: t, name: "" }));
  const full = lines ? 100 : top;

  return (
    <section aria-labelledby="volume">
      <h2 id="volume" className="font-semibold">
        {lines ? "Every line is one email. Its height is the score." : `Emails per ${unit}`}
      </h2>
      <div ref={box} className="mt-6">
        {width > 0 && (
          <div className={`relative ${gutter}`}>
            <div
              role="slider"
              tabIndex={0}
              aria-label={`Emails per ${unit}. Arrow keys choose a ${unit}, Enter lists its emails`}
              aria-orientation="horizontal"
              aria-valuemin={0}
              aria-valuemax={last}
              aria-valuenow={at ?? last}
              aria-valuetext={spoken ? inWords(spoken, unit) : ""}
              onPointerMove={follow}
              onPointerDown={follow}
              onPointerLeave={(e) => e.pointerType === "mouse" && setChosen(null)}
              onFocus={(e) => e.currentTarget.matches(":focus-visible") && setChosen((c) => c ?? last)}
              onBlur={() => setChosen(null)}
              onKeyDown={steer}
              onClick={(e) => (e.nativeEvent as globalThis.PointerEvent).pointerType === "mouse" && open(current)}
              className="relative h-48 touch-pan-y"
            >
              {rules.map((r) => (
                <div
                  key={`${r.name}${r.at}`}
                  aria-hidden
                  className="late absolute inset-x-0 h-px bg-line"
                  style={{ bottom: `${(100 * r.at) / full}%` }}
                >
                  <span className="absolute left-full ml-2 -translate-y-1/2 font-mono text-xs whitespace-nowrap text-muted">
                    {width < ROOMY ? "" : r.name}
                    {r.at.toLocaleString("en")}
                  </span>
                </div>
              ))}
              {/* The chosen column glides along with the pointer or the arrow keys. */}
              <div
                aria-hidden
                className="absolute inset-y-0 bg-ink/8 motion-safe:transition-[left,opacity] motion-safe:duration-150"
                style={{
                  width: `${100 / columns.length}%`,
                  left: `${(100 * (at ?? last)) / columns.length}%`,
                  opacity: at === null ? 0 : 1,
                }}
              />
              <div aria-hidden className="absolute inset-x-0 bottom-0 h-px bg-muted" />
              {lines ? (
                <Lines lines={lines} columns={columns.length} only={only} />
              ) : (
                <Bars columns={columns} top={top} only={only} />
              )}
              {current && at !== null && <Note column={current} unit={unit} place={(at + 0.5) / columns.length} />}
            </div>
            <Axis columns={columns} unit={unit} />
          </div>
        )}
      </div>
      <Legend stats={stats} lines={lines !== null} only={only} onFollow={setFollowed} />
      {children}
    </section>
  );
}

function Lines({ lines, columns, only }: { lines: DrawnLine[]; columns: number; only: RiskClass | null }) {
  return (
    <div aria-hidden className="absolute inset-0">
      {lines.map((line) => {
        const grave = line.risk_class === "CRITICAL";
        return (
          // Lines keep their identity, so they glide when the period changes and a new one grows.
          <div
            key={line.id}
            className={`absolute inset-y-0 motion-safe:transition-[left,opacity] motion-safe:duration-500 ${
              only && only !== line.risk_class ? "opacity-12" : ""
            }`}
            style={{ left: `calc(${(100 * (line.column + 0.5)) / columns}% + ${line.shift}px)` }}
          >
            <div
              className={`grow-y absolute bottom-0 -translate-x-1/2 ${grave ? "w-[2.5px]" : "w-0.5"} ${fillOf(line.risk_class)}`}
              style={{ height: `max(3px, ${line.score}%)`, animationDelay: `${Math.round((240 * line.column) / columns)}ms` }}
            >
              {grave && <div className="absolute -top-px left-1/2 size-[4.5px] -translate-x-1/2 bg-chart-critical" />}
            </div>
            {line.decided && (
              <div className="arrive absolute top-full mt-1 -ml-0.5 size-1 rounded-full bg-person" />
            )}
          </div>
        );
      })}
    </div>
  );
}

function Bars({ columns, top, only }: { columns: ChartColumn[]; top: number; only: RiskClass | null }) {
  const shown = only ? STACK.filter((s) => s.risk === only) : STACK;
  return (
    <div aria-hidden className="absolute inset-0 flex">
      {columns.map((c, i) => (
        <div key={c.first_day} className="min-w-0 flex-1">
          <div
            className="grow-y flex h-full flex-col-reverse items-center"
            style={{ animationDelay: `${Math.round((240 * i) / columns.length)}ms` }}
          >
            {/* Empty parts stay, so that a bar can shrink to nothing and grow again. */}
            {STACK.map((s) => {
              const count = shown.includes(s) ? countOf(c.counts, s.risk) : 0;
              const highest = shown.findLast((x) => countOf(c.counts, x.risk) > 0) === s;
              return (
                <div
                  key={s.risk}
                  className={`w-[72%] max-w-5 motion-safe:transition-[height] motion-safe:duration-500 ${s.fill} ${
                    count > 0 ? "min-h-0.5" : ""
                  } ${count > 0 && !highest ? "border-t border-bench" : ""}`}
                  style={{ height: `${(100 * count) / top}%` }}
                />
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
}

function Axis({ columns, unit }: { columns: ChartColumn[]; unit: Stats["unit"] }) {
  const last = columns.length - 1;
  return (
    <div aria-hidden className="relative mt-3 h-5 font-mono text-xs text-muted">
      {([["hidden sm:block", 5], ["sm:hidden", 3]] as const).map(([shown, room]) => (
        <div key={room} className={shown}>
          {labelled(columns.length, room).map((i) => {
            const c = columns[i];
            // The middle of the last column is too close to the edge for its label.
            const atEdge = i === last && columns.length > 10;
            return (
              c && (
                <span
                  key={i}
                  className="absolute whitespace-nowrap"
                  style={{
                    left: `${atEdge ? 100 : (100 * (i + 0.5)) / columns.length}%`,
                    transform: `translateX(${atEdge ? -100 : -50}%)`,
                  }}
                >
                  {axisName(c, unit)}
                </span>
              )
            );
          })}
        </div>
      ))}
    </div>
  );
}

/** Names every color with its number, and chooses a verdict to follow. */
function Legend({
  stats,
  lines,
  only,
  onFollow,
}: {
  stats: Stats;
  lines: boolean;
  only: RiskClass | null;
  onFollow: (risk: RiskClass | null) => void;
}) {
  const present = STACK.filter((s) => countOf(stats.counts, s.risk) > 0);
  const decided = stats.agreement.judged;
  return (
    <div className="mt-3 text-sm">
      <div role="group" aria-label="Verdict in the chart" className="-ml-3 flex flex-wrap">
        {[null, ...present.map((s) => s.risk)].map((risk) => (
          <button
            key={risk ?? "all"}
            type="button"
            aria-pressed={only === risk}
            onClick={() => onFollow(only === risk ? null : risk)}
            className="flex min-h-11 items-center gap-2 px-3 text-muted transition-colors duration-200 hover:text-ink aria-pressed:bg-raised aria-pressed:text-ink"
          >
            {risk ? (
              <>
                <Swatch risk={risk} />
                <span className="font-semibold text-ink tabular-nums">{countOf(stats.counts, risk).toLocaleString("en")}</span>
                {VERDICTS[risk].word}
              </>
            ) : (
              "All"
            )}
          </button>
        ))}
      </div>
      <div className="flex min-h-9 flex-wrap items-center gap-x-6 gap-y-1">
        {decided > 0 && (
          <p className="flex items-center gap-2 text-person">
            {lines && <span aria-hidden className="size-1.5 rounded-full bg-person" />}
            <span>
              <span className="font-semibold">{decided.toLocaleString("en")}</span> decided by a person
            </span>
          </p>
        )}
        {only && (
          <Link
            to={historyLink(stats.first_day, stats.last_day, [only])}
            className="arrive inline-flex min-h-9 items-center text-lens hover:underline"
          >
            List the emails rated {VERDICTS[only].word}
          </Link>
        )}
      </div>
    </div>
  );
}

/** Critical has a square on top, so it differs from High without its color too. */
const Swatch = ({ risk }: { risk: RiskClass }) => (
  <span aria-hidden className={`relative h-3.5 shrink-0 ${risk === "INSUFFICIENT_EVIDENCE" ? "w-1.5" : "w-[3px]"} ${fillOf(risk)}`}>
    {risk === "CRITICAL" && <span className="absolute -top-px -left-px size-[5px] bg-chart-critical" />}
  </span>
);

const inWords = (column: ChartColumn, unit: Stats["unit"]) => {
  const parts = STACK.filter((s) => countOf(column.counts, s.risk) > 0).map(
    (s) => `${countOf(column.counts, s.risk)} ${VERDICTS[s.risk].word}`,
  );
  return `${columnName(column, unit)}: ${parts.join(", ") || "no emails"}`;
};

function Note({ column, unit, place }: { column: ChartColumn; unit: Stats["unit"]; place: number }) {
  const total = totalOf(column.counts);
  const right = place > 0.5;
  return (
    <div
      aria-hidden
      className="sheet pointer-events-none absolute top-0 z-10 w-48 p-4 text-sm motion-safe:transition-[left] motion-safe:duration-150"
      style={{ left: `${100 * place}%`, transform: `translateX(${right ? "calc(-100% - 16px)" : "16px"})` }}
    >
      <p className="font-semibold">{columnName(column, unit)}</p>
      {total === 0 ? (
        <p className="mt-1 text-sheet-muted">No emails</p>
      ) : (
        <ul className="mt-2 space-y-1">
          {[...STACK]
            .reverse()
            .filter((s) => countOf(column.counts, s.risk) > 0)
            .map((s) => (
              <li key={s.risk} className="flex items-center gap-2">
                <span className={`h-0.5 w-3 shrink-0 ${s.fill}`} />
                <span className="font-semibold tabular-nums">{countOf(column.counts, s.risk)}</span>
                <span className="text-sheet-muted">{VERDICTS[s.risk].word}</span>
              </li>
            ))}
        </ul>
      )}
    </div>
  );
}
