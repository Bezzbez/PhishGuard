import type { CaseEvent, CaseStatus } from "../../lib/api";
import { filterQuery, paged } from "../history/filters";

export const STATUSES: readonly CaseStatus[] = ["NEW", "UNDER_REVIEW", "REVIEWED", "CLOSED"];
export const STATUS_LABEL: Record<CaseStatus, string> = {
  NEW: "New",
  UNDER_REVIEW: "Under review",
  REVIEWED: "Reviewed",
  CLOSED: "Closed",
};

/** What the button says that moves a case from one status to another. */
export function moveLabel(from: CaseStatus, to: CaseStatus): string {
  if (to === "CLOSED") return "Close the case";
  if (to === "REVIEWED") return "Mark as reviewed";
  if (from === "CLOSED") return "Reopen the case";
  if (from === "REVIEWED") return "Back to review";
  return "Start the review";
}

export function eventText(event: CaseEvent): string {
  const person = event.person ?? "someone";
  switch (event.action) {
    case "created":
      return "opened the case";
    case "renamed":
      return "changed the title";
    case "assigned":
      return `assigned the case to ${person}`;
    case "unassigned":
      return "removed the assignee";
    case "status_changed":
      return event.before && event.after
        ? `moved the case from ${STATUS_LABEL[event.before]} to ${STATUS_LABEL[event.after]}`
        : "changed the status";
    case "note_added":
      return "added a note";
    case "analysis_added":
      return "added an email";
    case "analysis_removed":
      return "removed an email from the case";
    case "analysis_deleted":
      return "deleted the analysis of an email";
    case "analysis_expired":
      return "deleted an analysis that was past its storage limit";
    case "shared":
      return `shared the case with ${person}`;
    case "unshared":
      return `stopped sharing the case with ${person}`;
    default:
      return event.action;
  }
}

export function caseQuery(params: URLSearchParams): string {
  return paged(filterQuery(params, ["q", "status", "mine"]), params);
}
