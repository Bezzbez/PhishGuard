import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { type CSSProperties, useState } from "react";
import { Link } from "react-router";
import { Loading } from "../../components/Loading";
import { fetchHistory } from "../../lib/api";
import { analysisQuery } from "../analysis/analysis-query";
import { VERDICTS, numberFindings } from "../analysis/evidence";
import { openingStep } from "../analysis/opening";
import { Specimen } from "../analysis/Specimen";
import { Strongest } from "../analysis/Strongest";
import { ago } from "./dashboard";
import { REFRESH_MS, useNow } from "./live";

const QUEUE = "risk=CRITICAL&risk=HIGH&undecided=true&sort=newest&limit=1";

/** The next email that needs a person, whatever period the numbers show. */
export function Waiting({ live }: { live: boolean }) {
  const queue = useQuery({
    queryKey: ["waiting"],
    queryFn: () => fetchHistory(QUEUE),
    refetchInterval: live && REFRESH_MS,
    refetchOnMount: "always",
  });
  const next = queue.data?.items[0];
  return (
    <section aria-labelledby="waiting" className="min-w-0">
      <h2 id="waiting" className="text-sm text-muted">
        Newest High or Critical email without a decision
      </h2>
      {queue.isError && (
        <p role="alert" className="problem mt-3">
          {queue.error.message}
        </p>
      )}
      {queue.isPending && <Shape />}
      {next && <Email id={next.id} more={(queue.data?.total ?? 1) - 1} />}
      {queue.data && !next && (
        <div className="arrive mt-3 border-t border-line pt-6">
          <p className="text-xl font-semibold tracking-[-0.02em]">No High or Critical email waits for a decision.</p>
          <p className="mt-2 text-muted">
            The next one appears here. Emails rated Medium or Low can be phishing too: check them in{" "}
            <Link to="/history?risk=MEDIUM&risk=LOW" className="text-lens underline underline-offset-4 hover:text-ink">
              History
            </Link>
            .
          </p>
        </div>
      )}
    </section>
  );
}

const Shape = () => (
  <Loading text="Loading the email…">
    <div className="mt-3 h-14 w-56 bg-raised" />
    <div className="mt-5 h-72 bg-raised" />
  </Loading>
);

function Email({ id, more }: { id: string; more: number }) {
  // The email before it stays until the new one is here, so nothing flickers.
  const saved = useQuery({ ...analysisQuery(id), placeholderData: keepPreviousData });
  const now = useNow(20_000);
  const [first] = useState(id);
  const [picked, setPicked] = useState<{ id: string; rule: string | null }>({ id, rule: null });
  if (saved.isError) {
    return (
      <p role="alert" className="problem mt-3">
        {saved.error.message}
      </p>
    );
  }
  if (!saved.data) return <Shape />;
  const { id: shown, result, created_at } = saved.data;
  const findings = numberFindings(result);
  const verdict = VERDICTS[result.risk_class];
  const active = picked.id === shown ? picked.rule : null;
  const select = (rule: string | null) => setPicked({ id: shown, rule });
  return (
    // An email that arrives while somebody watches lights up like a new result.
    <div
      key={shown}
      className={shown === first ? "arrive" : "arrive opening"}
      style={{ "--step": `${openingStep(findings.length)}ms` } as CSSProperties}
    >
      <p className="mt-1 flex flex-wrap items-baseline justify-between gap-x-4">
        <span className={`text-6xl leading-none font-bold tracking-[-0.05em] ${verdict.color}`}>{verdict.word}</span>
        <span className="text-sm text-muted">
          {result.score} of 100, <time dateTime={created_at}>{ago(created_at, now)}</time>
        </span>
      </p>
      {/* Reached with the Tab key, so that a long email can be scrolled without a mouse. */}
      <div tabIndex={0} role="region" aria-label="The waiting email" className="mt-5 max-h-[27rem] overflow-y-auto">
        <Specimen compact result={result} findings={findings} active={active} onSelect={select} />
      </div>
      <Strongest findings={findings} active={active} onSelect={select} />
      <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2">
        <Link
          to={`/analyses/${shown}`}
          className="flex min-h-11 items-center bg-lens px-4 text-sm font-semibold text-bench transition-colors duration-200 hover:bg-ink"
        >
          Open the result
        </Link>
        {more > 0 && (
          <p className="text-sm text-muted">
            {more.toLocaleString("en")} more {more === 1 ? "waits" : "wait"} for a decision
          </p>
        )}
      </div>
    </div>
  );
}
