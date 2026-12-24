import { useQuery } from "@tanstack/react-query";
import { useId } from "react";
import { Link } from "react-router";
import { formatTime } from "../../lib/time";
import { type IndicatorDetails, fetchSeenElsewhere } from "./api";
import { emailCount, indicatorLink, kindLabel } from "./indicators";
import { Judgement } from "./Judgement";
import { Related } from "./Related";

/** What this email has in common with others examined here. Only for analysts and administrators. */
export function SeenBefore({ analysisId }: { analysisId: string }) {
  const id = useId();
  const seen = useQuery({
    queryKey: ["seen", analysisId],
    queryFn: () => fetchSeenElsewhere(analysisId),
    refetchOnMount: "always",
  });
  if (seen.isPending) return null;
  if (!seen.data) {
    return (
      <p role="alert" className="mt-16 text-sm problem">
        This email could not be compared with others. {seen.error?.message}
      </p>
    );
  }
  const { items, total, left_out: leftOut, compared } = seen.data;
  const common =
    leftOut === 0
      ? ""
      : `${leftOut === 1 ? "1 thing it shares" : `${leftOut} things it shares`} with other emails ${leftOut === 1 ? "is" : "are"} not shown, because the domain is trusted or very common.`;
  if (items.length === 0) {
    return (
      <p className="mt-16 text-sm text-muted">
        {compared === 0
          ? "No links, files or outside senders were stored for this email, so it was not compared with others."
          : `Nothing worth noting is shared with other emails examined here. ${common}`}
      </p>
    );
  }
  return (
    <section aria-labelledby={id} className="mt-20">
      <h2 id={id} className="section-title">
        Also in other emails
      </h2>
      <p className="mt-3 max-w-2xl text-sm text-muted">
        Compared only with emails examined on this server, not with an external list. Sender addresses
        can be forged.
      </p>
      <ol aria-label="Shared with other emails" className="mt-6 border-t border-line">
        {items.map((item) => (
          <Row key={item.id} item={item} />
        ))}
      </ol>
      {(total > items.length || common) && (
        <p className="mt-4 text-sm text-muted">
          {total > items.length && `${total - items.length} more are not listed here. `}
          {common}
        </p>
      )}
    </section>
  );
}

function Row({ item }: { item: IndicatorDetails }) {
  return (
    <li className="grid gap-x-8 gap-y-2 border-b border-line py-5 md:grid-cols-[10rem_minmax(0,1fr)_20rem]">
      <Judgement item={item} />
      <div className="min-w-0">
        <p className="line-clamp-3 font-mono text-sm break-all [font-variant-ligatures:none]">{item.value}</p>
        <p className="mt-1 text-sm text-muted">
          {kindLabel(item.kind)},{" "}
          {item.first_seen ? (
            <>
              in {item.emails === 1 ? "1 other email" : `${item.emails.toLocaleString("en")} other emails`}, first seen{" "}
              <time dateTime={item.first_seen}>{formatTime(item.first_seen)}</time>
            </>
          ) : (
            "in no other email that is still stored"
          )}
        </p>
        {item.reason && (
          <p className="mt-1 text-sm break-words">
            “{item.reason}”
          </p>
        )}
      </div>
      <div className="min-w-0">
        <Related item={item} />
        <Link to={indicatorLink(item)} className="inline-block py-1 text-sm text-lens hover:underline">
          {item.emails > item.analyses.length ? `Show all ${emailCount(item.emails + 1)}` : "Classify it"}
          <span className="sr-only"> for {item.value}</span>
        </Link>
      </div>
    </li>
  );
}
