import { CopyButton } from "../../components/ui";
import { type NumberedFinding, SIGNS, findingToText } from "./evidence";

export function Notes({
  findings,
  active,
  onSelect,
}: {
  findings: NumberedFinding[];
  active: string | null;
  onSelect: (id: string | null) => void;
}) {
  if (findings.length === 0) {
    return (
      <p className="py-6 text-muted">
        No rule matched this email. That is not proof that it is safe: see below for what was not
        checked.
      </p>
    );
  }
  return (
    <ol>
      {findings.map((f) => {
        const open = active === f.rule_id;
        return (
          <li key={f.rule_id} data-note={f.rule_id} className="border-b border-line last:border-0">
            <h3>
              <button
                type="button"
                aria-expanded={open}
                onClick={() => onSelect(open ? null : f.rule_id)}
                className="grid min-h-14 w-full grid-cols-[2rem_minmax(0,1fr)_auto] items-baseline gap-x-2 py-4 text-left hover:text-lens"
              >
                <span className={`font-mono ${open ? "text-lens" : "text-muted"}`}>{f.number}</span>
                <span className={open ? "text-xl leading-snug font-semibold" : "font-medium"}>
                  {f.title}
                </span>
                <span className="font-mono text-sm text-muted">+{f.points}</span>
              </button>
            </h3>
            {open && (
              <div className="space-y-4 pb-6 pl-10 text-[15px]">
                <p>
                  <span className={`font-medium ${SIGNS[f.severity].color}`}>
                    {SIGNS[f.severity].text} sign.
                  </span>{" "}
                  {f.description}
                </p>
                <dl className="space-y-2">
                  {f.evidence.map((item, i) => (
                    <div key={i}>
                      <dt className="text-sm text-muted">{item.label}</dt>
                      <dd className="font-mono text-sm break-words">{item.value}</dd>
                    </div>
                  ))}
                </dl>
                <p>
                  <span className="text-muted">What to do: </span>
                  {f.recommended_action}
                </p>
                <p>
                  <span className="text-muted">Could be innocent: </span>
                  {f.innocent_explanations.join(" ")}
                </p>
                <CopyButton text={findingToText(f)} label="Copy this evidence" />
              </div>
            )}
          </li>
        );
      })}
    </ol>
  );
}
