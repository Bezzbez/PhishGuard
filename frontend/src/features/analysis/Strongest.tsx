import type { NumberedFinding } from "./evidence";

const STRONGEST = 3;

/** The first findings of an email, for places without room for all. */
export function Strongest({
  findings,
  active,
  onSelect,
}: {
  findings: NumberedFinding[];
  active: string | null;
  onSelect: (rule: string | null) => void;
}) {
  const listed = findings.filter((f) => f.number <= STRONGEST || f.rule_id === active);
  return (
    <section aria-label="Findings" className="mt-5">
      <h3 className="text-sm text-muted">
        {findings.length === 0
          ? "No rule matched. That is not proof that it is safe."
          : findings.length <= STRONGEST
            ? `${findings.length} ${findings.length === 1 ? "finding" : "findings"}`
            : `The ${STRONGEST} strongest of ${findings.length} findings`}
      </h3>
      <ol>
        {listed.map((f) => (
          <li key={f.rule_id} className="border-b border-line">
            <button
              type="button"
              aria-pressed={active === f.rule_id}
              onClick={() => onSelect(active === f.rule_id ? null : f.rule_id)}
              className="grid min-h-11 w-full grid-cols-[1.5rem_minmax(0,1fr)_auto] items-baseline gap-x-2 py-2.5 text-left text-[15px] hover:text-lens aria-pressed:text-lens"
            >
              <span className="font-mono text-sm text-muted">{f.number}</span>
              <span className="font-medium">{f.title}</span>
              <span className="font-mono text-sm text-muted">+{f.points}</span>
            </button>
          </li>
        ))}
      </ol>
    </section>
  );
}
