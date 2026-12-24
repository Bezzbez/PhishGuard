import type { CSSProperties, ReactNode } from "react";
import type { AnalysisResult, Place } from "../../lib/api";
import {
  type NumberedFinding,
  findingsAt,
  marksAt,
  segment,
  strongest,
} from "./evidence";

interface Props {
  result: AnalysisResult;
  findings: NumberedFinding[];
  active: string | null;
  onSelect: (id: string) => void;
  /** For the preview beside a list. */
  compact?: boolean;
}

/** The email, laid open. Everything here is plain text: no markup from the email is used. */
export function Specimen({ result, findings, active, onSelect, compact = false }: Props) {
  const { email } = result;
  const stain = (hits: NumberedFinding[], children: ReactNode, key?: number) => (
    <Stain key={key} findings={hits} active={active} onSelect={onSelect}>
      {children}
    </Stain>
  );
  const marked = (text: string, place: Place) =>
    segment(text, marksAt(findings, place)).map((part, i) =>
      part.findings.length > 0 ? stain(part.findings, part.text, i) : part.text,
    );
  const byRule = (ids: readonly string[], extra: NumberedFinding[] = []) => [
    ...new Set([...findings.filter((f) => ids.includes(f.rule_id)), ...extra]),
  ];

  const headers: { label: string; values: readonly string[]; place?: Place }[] = [
    { label: "From", values: email.from_, place: "from" },
    { label: "Reply to", values: email.reply_to, place: "reply_to" },
    { label: "Bounces to", values: email.return_path, place: "return_path" },
    { label: "To", values: email.to },
    { label: "Date", values: [email.date].filter(Boolean), place: "date" },
    { label: "Message ID", values: [email.message_id].filter(Boolean), place: "message_id" },
  ];
  const isEmail = result.input_type === "email";

  return (
    <article className={`sheet lit min-w-0 self-start px-5 ${compact ? "py-5" : "py-7 sm:px-10 sm:py-10"}`} aria-label="The email">
      {isEmail && (
        <>
          <dl className="grid grid-cols-[6rem_minmax(0,1fr)] gap-y-1.5 text-sm">
            {headers.map(({ label, values, place }) => {
              const hits = place ? findingsAt(findings, place) : [];
              if (values.length === 0 && hits.length === 0) return null;
              const shown = values.join(", ") || "(missing)";
              return (
                <div key={label} className="contents">
                  <dt className="text-sheet-muted">{label}</dt>
                  <dd className="font-mono text-[13px] break-words">
                    {hits.length > 0 ? stain(hits, shown) : shown}
                  </dd>
                </div>
              );
            })}
          </dl>
          <h2 className={`leading-tight font-semibold tracking-[-0.025em] break-words ${compact ? "mt-5 text-xl" : "mt-7 text-2xl sm:text-3xl"}`}>
            {email.subject ? marked(email.subject, "subject") : "(no subject)"}
          </h2>
        </>
      )}

      <div className={`max-w-[68ch] leading-relaxed break-words whitespace-pre-line ${compact ? "mt-4 text-[15px]" : "mt-6"}`}>
        {email.text ? (
          marked(email.text, "body")
        ) : (
          <span className="text-sheet-muted">There is no readable text in this email.</span>
        )}
        {email.text_shortened && (
          <p className="mt-4 text-sm text-sheet-muted">
            Shortened: only the opening and the passages around the evidence are saved. […] marks
            what was left out.
          </p>
        )}
      </div>

      {result.urls.length > 0 && (
        <Section title={`Where its links really go (${result.urls.length})`}>
          {result.urls.slice(0, 50).map((url, i) => {
            const own = findings.filter((f) =>
              f.evidence.some((e) => e.place === "urls" && e.mark === url.defanged),
            );
            const hits = byRule(url.rule_ids, own);
            const address = <span className="font-mono text-[13px] break-all">{url.defanged}</span>;
            return (
              <li key={i} className="py-3">
                <p className="mb-1 text-sm text-sheet-muted">
                  {url.display_text ? `“${url.display_text}”` : `Found in: ${url.source}`}
                  {url.unwrapped && ", decoded from a link rewriter"}
                </p>
                {hits.length > 0 ? stain(hits, address) : address}
              </li>
            );
          })}
          {result.urls.length > 50 && (
            <li className="py-3 text-sm text-sheet-muted">
              {result.urls.length - 50} more links were checked and are not listed here.
            </li>
          )}
        </Section>
      )}

      {result.attachments.length > 0 && (
        <Section title={`Attached files (${result.attachments.length})`}>
          {result.attachments.map((file, i) => {
            const hits = byRule(file.rule_ids);
            const name = (
              <span className="font-mono text-sm break-all">{file.filename || "(no name)"}</span>
            );
            return (
              <li key={i} className="py-3">
                {hits.length > 0 ? stain(hits, name) : name}
                <p className="mt-1 text-sm text-sheet-muted">
                  {file.size.toLocaleString("en")} bytes, declared as {file.declared_type}, first
                  bytes: {file.detected_type}
                </p>
                <p className="font-mono text-xs break-all text-sheet-muted">SHA-256 {file.sha256}</p>
              </li>
            );
          })}
        </Section>
      )}
    </article>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mt-9 border-t border-sheet-ink pt-4">
      <h3 className="font-semibold">{title}</h3>
      <ul className="divide-y divide-sheet-line">{children}</ul>
    </section>
  );
}

function Stain({
  findings,
  active,
  onSelect,
  children,
}: {
  findings: NumberedFinding[];
  active: string | null;
  onSelect: (id: string) => void;
  children: ReactNode;
}) {
  const current = findings.find((f) => f.rule_id === active);
  // Clicking again moves through the findings that share these words.
  const next = findings[(current ? findings.indexOf(current) + 1 : 0) % findings.length];
  if (!next) return <>{children}</>;
  const label = findings.map((f) => `${f.number}: ${f.title}`).join("; ");
  return (
    <button
      type="button"
      className="stain"
      style={{ "--n": (findings[0]?.number ?? 1) - 1 } as CSSProperties}
      data-severity={strongest(findings)}
      data-active={current !== undefined}
      data-rules={findings.map((f) => f.rule_id).join(" ")}
      title={label}
      onClick={() => onSelect(next.rule_id)}
    >
      {children}
      <sup className="ml-0.5 font-mono text-[0.7em] font-bold no-underline">
        <span className="sr-only"> finding </span>
        {findings.map((f) => f.number).join(",")}
      </sup>
    </button>
  );
}
