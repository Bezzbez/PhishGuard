import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router";
import { AnalysisRow } from "../../components/AnalysisRow";
import { Pager } from "../../components/list";
import { type DisagreementReport, fetchDisagreements } from "../../lib/api";
import { kindLabel } from "../analysis/verdicts";
import { paged } from "./filters";

const KINDS = [
  { id: "missed", label: "Missed phishing" },
  { id: "false_alarm", label: "False alarms" },
] as const;

export function DisagreementsPage() {
  const [params, setParams] = useSearchParams();
  const kind = params.get("kind") === "false_alarm" ? "false_alarm" : "missed";
  const query = paged(new URLSearchParams({ kind }), params);
  const report = useQuery({
    queryKey: ["disagreements", query],
    queryFn: () => fetchDisagreements(query),
    placeholderData: keepPreviousData,
    refetchOnMount: "always",
  });
  const data = report.data;
  return (
    <main className="mx-auto max-w-[1400px] px-4 pt-8 pb-24 sm:px-8">
      <h1 className="page-title">Disagreements</h1>
      <p className="mt-5 max-w-2xl text-muted">
        Where analysts decided something else than the rules. The newest verdict on each email
        counts. High and Critical count as flagged, and flagged spam counts as a false alarm.
      </p>
      {report.isPending && <p role="status" className="mt-10 text-muted">Loading the report…</p>}
      {report.isError && (
        <p role="alert" className="mt-10 problem">
          {report.error.message}
        </p>
      )}
      {data && data.judged === 0 && (
        <p className="mt-12 border-t border-line py-12 text-2xl font-semibold tracking-[-0.025em]">
          No analyst has recorded a verdict yet.
        </p>
      )}
      {data && data.judged > 0 && (
        <>
          <Totals data={data} />
          <div role="group" aria-label="Kind of disagreement" className="mt-12 -ml-3 flex flex-wrap">
            {KINDS.map((k) => (
              <button
                key={k.id}
                type="button"
                aria-pressed={k.id === kind}
                onClick={() => setParams({ kind: k.id })}
                className="min-h-11 px-3 text-muted hover:text-ink aria-pressed:bg-sheet aria-pressed:font-medium aria-pressed:text-sheet-ink"
              >
                {k.label}
              </button>
            ))}
          </div>
          <div className="mt-4 grid grid-cols-1 gap-x-16 gap-y-12 lg:grid-cols-[minmax(0,1fr)_22rem]">
            <section aria-label="Emails">
              {data.items.length > 0 ? (
                <ol className={`border-t border-line ${report.isPlaceholderData ? "opacity-50" : ""}`}>
                  {data.items.map(({ analysis, verdict }) => (
                    <AnalysisRow key={analysis.id} item={{ ...analysis, decision: null }}>
                      <p className="max-w-prose text-sm break-words whitespace-pre-wrap">
                        <span className="font-semibold text-person">
                          {verdict.author}: {kindLabel(verdict.kind)}.
                        </span>{" "}
                        {verdict.reason}
                      </p>
                    </AnalysisRow>
                  ))}
                </ol>
              ) : (
                <p className="border-t border-line py-10 text-muted">There are none.</p>
              )}
              <Pager
                params={params}
                total={kind === "missed" ? data.missed : data.false_alarms}
                onChange={setParams}
              />
            </section>
            {kind === "false_alarm" && data.rules.length > 0 && (
              <section aria-label="Rules in false alarms">
                <h2 className="text-2xl font-semibold tracking-[-0.025em]">Rules behind them</h2>
                <ol className="mt-4 border-t border-line">
                  {data.rules.map((rule) => (
                    <li key={rule.rule_id} className="flex justify-between gap-4 border-b border-line py-3">
                      <span className="min-w-0">
                        {rule.title}
                        <span className="block font-mono text-xs break-all text-muted">{rule.rule_id}</span>
                      </span>
                      <span className="font-mono text-lg">{rule.count}</span>
                    </li>
                  ))}
                </ol>
                <p className="mt-3 text-sm text-muted">
                  The number of false alarms in which each rule fired. An email can have several.
                </p>
              </section>
            )}
          </div>
        </>
      )}
    </main>
  );
}

function Totals({ data }: { data: DisagreementReport }) {
  const totals = [
    { label: "emails judged", value: data.judged },
    { label: "analyst and rules agree", value: data.agreed },
    { label: "missed phishing", value: data.missed },
    { label: "false alarms", value: data.false_alarms },
    { label: "not sure", value: data.unsure },
  ];
  return (
    <dl className="mt-10 flex flex-wrap gap-x-12 gap-y-6 border-t border-line pt-6">
      {totals.map((t) => (
        <div key={t.label} className="flex flex-col-reverse">
          <dt className="text-sm text-muted">{t.label}</dt>
          <dd className="text-5xl font-semibold tracking-[-0.045em]">{t.value.toLocaleString("en")}</dd>
        </div>
      ))}
    </dl>
  );
}
