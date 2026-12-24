import { Link } from "react-router";
import { formatTime } from "../../lib/time";
import { VERDICTS } from "../analysis/evidence";
import type { IndicatorDetails } from "./api";

/** The emails and cases in which an indicator was seen. */
export function Related({ item }: { item: Pick<IndicatorDetails, "value" | "analyses" | "cases"> }) {
  return (
    <>
      <ul aria-label={`Emails with ${item.value}`} className="space-y-1">
        {item.analyses.map((a) => {
          const verdict = VERDICTS[a.risk_class];
          return (
            <li key={a.id} className="text-sm">
              <Link to={`/analyses/${a.id}`} className="inline-block max-w-full py-1 break-words text-lens hover:underline">
                {a.subject || a.name}
              </Link>{" "}
              <span className={verdict.color}>{verdict.word}</span>{" "}
              <time dateTime={a.created_at} className="text-muted">
                {formatTime(a.created_at)}
              </time>
            </li>
          );
        })}
      </ul>
      {item.cases.length > 0 && (
        <ul aria-label={`Cases with ${item.value}`} className="mt-1 space-y-1">
          {item.cases.map((c) => (
            <li key={c.id} className="text-sm">
              <Link to={`/cases/${c.id}`} className="inline-block max-w-full py-1 break-words text-lens hover:underline">
                Case {c.number}: {c.title}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
