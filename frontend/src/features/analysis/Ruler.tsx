import type { CSSProperties } from "react";
import type { AnalysisResult, Severity } from "../../lib/api";
import type { NumberedFinding } from "./evidence";

const FILL: Record<Severity, string> = {
  high: "bg-critical",
  medium: "bg-medium",
  low: "bg-[#8b98a3]",
  info: "bg-[#8b98a3]",
};

/** The score drawn as what it is: the findings laid end to end on a 100-point scale. */
export function Ruler({
  result,
  findings,
  active,
  onSelect,
}: {
  result: AnalysisResult;
  findings: NumberedFinding[];
  active: string | null;
  onSelect: (id: string) => void;
}) {
  const total = findings.reduce((sum, f) => sum + f.points, 0);
  const scale = Math.max(100, total);
  const at = (points: number) => `${(points / scale) * 100}%`;
  const { medium, high, critical } = result.thresholds;
  const ticks = [
    { points: medium, label: "Medium" },
    { points: high, label: "High" },
    { points: critical, label: "Critical" },
  ];
  return (
    <section aria-label="How the score adds up">
      <div className="flex h-12 bg-raised">
        {findings.map((f) => (
          <button
            key={f.rule_id}
            type="button"
            title={`${f.title}: ${f.points} points`}
            aria-label={`Finding ${f.number}: ${f.title}, ${f.points} points`}
            aria-current={active === f.rule_id}
            onClick={() => onSelect(f.rule_id)}
            style={{ width: at(f.points), "--n": f.number - 1 } as CSSProperties}
            className={`ruler-block ${FILL[f.severity]} min-w-0 overflow-hidden border-r-2 border-bench text-left font-mono text-sm font-semibold text-bench hover:brightness-110 aria-[current=true]:shadow-[inset_0_-7px_0_var(--color-ink)]`}
          >
            <span className="pl-2">{f.points / scale > 0.028 ? f.number : ""}</span>
          </button>
        ))}
      </div>
      <div className="relative h-12 font-mono text-xs text-muted" aria-hidden>
        {ticks.map((t) => (
          <span
            key={t.label}
            style={{ left: at(t.points) }}
            className="absolute top-0 border-l border-muted pt-2 pl-1.5"
          >
            {t.points}
            <span className="hidden sm:inline"> {t.label}</span>
          </span>
        ))}
        <span
          style={{ right: `${100 - (100 / scale) * 100}%` }}
          className="absolute top-0 border-r border-muted pt-2 pr-1.5"
        >
          100
        </span>
      </div>
      <p className="max-w-3xl text-sm text-muted">
        <strong className="mr-1 text-2xl font-semibold tracking-tight text-ink">
          {result.score}
        </strong>
        of 100.{" "}
        {findings.length === 0
          ? "No rule found anything."
          : total > 100.5
            ? `The findings add up to ${Math.round(total)}, and the score stops at 100.`
            : "Each block is one finding, as wide as the points it adds."}{" "}
        This is a count of evidence, not a probability.
      </p>
    </section>
  );
}
