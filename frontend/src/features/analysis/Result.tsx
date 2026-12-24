import { type CSSProperties, type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { CopyButton } from "../../components/ui";
import type { AnalysisResult } from "../../lib/api";
import { Coverage } from "./Coverage";
import { VERDICTS, numberFindings, resultToText } from "./evidence";
import { Leader } from "./Leader";
import { Notes } from "./Notes";
import { isUnseen, markSeen, openingStep } from "./opening";
import { Ruler } from "./Ruler";
import { Specimen } from "./Specimen";

export function Result({
  id,
  result,
  onOpenEmbedded,
  children,
}: {
  id: string;
  result: AnalysisResult;
  /** Null when the original email is no longer at hand. */
  onOpenEmbedded: ((index: number) => void) | null;
  /** What people decided, below the evidence. */
  children: ReactNode;
}) {
  const findings = useMemo(() => numberFindings(result), [result]);
  const [active, setActive] = useState<string | null>(findings[0]?.rule_id ?? null);
  const table = useRef<HTMLDivElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const verdict = VERDICTS[result.risk_class];

  const [opening] = useState(() => isUnseen(id));
  const traces = useMemo(() => (opening ? findings.slice(1).map((f) => f.rule_id) : []), [opening, findings]);
  useEffect(() => markSeen(id), [id]);
  useEffect(() => heading.current?.focus(), []);

  const reveal = (id: string) => {
    setActive(id);
    // Wait for the note to open before measuring where it is.
    requestAnimationFrame(() =>
      table.current?.querySelector(`[data-note="${id}"]`)?.scrollIntoView({ block: "nearest" }),
    );
  };

  return (
    <main
      className={`mx-auto max-w-[1400px] px-4 pt-8 pb-24 sm:px-8 lg:pt-12 ${opening ? "opening" : ""}`}
      style={{ "--step": `${openingStep(findings.length)}ms` } as CSSProperties}
    >
      <div className="grid items-end gap-x-12 gap-y-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <h1
          ref={heading}
          tabIndex={-1}
          className={`verdict-word outline-none ${verdict.color} ${result.risk_class === "INSUFFICIENT_EVIDENCE" ? "long" : ""}`}
        >
          <span className="sr-only">Risk: </span>
          {verdict.word}
        </h1>
        <div>
          {result.risk_class === "LOW" ? (
            <p role="note" className="border-l-4 border-ink pl-4 text-xl leading-snug font-medium">
              {verdict.advice}
            </p>
          ) : (
            <p className="text-xl leading-snug font-medium">{verdict.advice}</p>
          )}
          <p className="mt-2 text-muted">{result.class_reason}</p>
        </div>
      </div>

      <div className="mt-10">
        <Ruler result={result} findings={findings} active={active} onSelect={reveal} />
      </div>

      {result.embedded_messages.length > 0 && (
        <div className="mt-10 bg-raised p-5">
          <p className="font-medium">Another email is attached to this one.</p>
          <ul className="mt-2 space-y-2">
            {result.embedded_messages.map((m) => (
              <li key={m.index}>
                {onOpenEmbedded ? (
                  <button
                    type="button"
                    onClick={() => onOpenEmbedded(m.index)}
                    className="min-h-9 text-left text-lens underline underline-offset-4"
                  >
                    Examine “{m.subject || "no subject"}” from {m.sender || "an unknown sender"}
                  </button>
                ) : (
                  <>
                    “{m.subject || "no subject"}” from {m.sender || "an unknown sender"}
                  </>
                )}
              </li>
            ))}
          </ul>
          {!onOpenEmbedded && (
            <p className="mt-2 text-sm text-muted">
              To examine it, upload the attached email as its own file.
            </p>
          )}
        </div>
      )}

      <div
        ref={table}
        className="relative mt-12 grid gap-x-14 gap-y-10 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]"
      >
        <Specimen result={result} findings={findings} active={active} onSelect={reveal} />
        <section aria-label="Findings">
          <div className="flex flex-wrap items-baseline justify-between gap-x-6 pb-2">
            <h2 className="text-2xl font-semibold tracking-[-0.025em]">
              {findings.length === 0
                ? "No findings"
                : findings.length === 1
                  ? "1 finding"
                  : `${findings.length} findings`}
            </h2>
            <CopyButton text={resultToText(result)} label="Copy the full result" />
          </div>
          <Notes findings={findings} active={active} onSelect={setActive} />
        </section>
        <Leader active={active} traces={traces} />
      </div>

      <Coverage result={result} />
      {children}
    </main>
  );
}
