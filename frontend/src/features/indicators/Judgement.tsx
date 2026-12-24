import { CircleDashed, CircleQuestionMark, OctagonAlert, ShieldQuestionMark, ThumbsUp } from "lucide-react";
import type { Classification, Indicator } from "./api";
import { classOf } from "./indicators";

const ICONS: Record<Classification, typeof OctagonAlert> = {
  malicious: OctagonAlert,
  suspicious: ShieldQuestionMark,
  benign: ThumbsUp,
  unknown: CircleQuestionMark,
};

/** Violet, because a person decided it. The rules never classify an indicator. */
export function Judgement({ item }: { item: Pick<Indicator, "classification" | "classified_at" | "classified_by"> }) {
  const judged = item.classified_at !== null;
  const Icon = judged ? ICONS[item.classification] : CircleDashed;
  return (
    <div className={`min-w-0 ${judged ? "text-person" : "text-muted"}`}>
      <p className="flex items-center gap-2 font-semibold">
        <Icon size={16} aria-hidden className="shrink-0" />
        {classOf(item.classification).label}
      </p>
      <p className="truncate text-sm text-muted">
        {judged ? (item.classified_by ? `by ${item.classified_by}` : "") : "Not judged yet"}
      </p>
    </div>
  );
}
