import type { AuditEvent } from "../../lib/api";

const ACTIONS: Record<string, string> = {
  "login.succeeded": "Signed in",
  "login.failed": "Failed sign-in",
  logout: "Signed out",
  "second_step.enabled": "Turned on their second step",
  "second_step.disabled": "Turned off their second step",
  "second_step.codes_replaced": "Created new recovery codes",
  "second_step.failed": "Wrong second-step code",
  "second_step.reset": "Removed someone's second step",
  "settings.require_second_step_changed": "Changed the second-step requirement",
  "password.set": "Chose a new password",
  "password.link_created": "Created a password link",
  "user.created": "Added a user",
  "user.role_changed": "Changed a role",
  "user.renamed": "Renamed a user",
  "user.deactivated": "Deactivated a user",
  "user.reactivated": "Reactivated a user",
  "settings.dkim_lookup_changed": "Changed the DKIM lookup",
  "settings.original_days_changed": "Changed how long emails are kept",
  "indicator.classified": "Classified an indicator",
  "indicator.exported": "Exported indicators",
  "allowlist.added": "Trusted a domain",
  "allowlist.removed": "Stopped trusting a domain",
  "batch.created": "Examined several emails",
  "batch.exported": "Exported the summary of several emails",
  "case.report_created": "Downloaded a report",
  "original.examined_again": "Examined a kept email again",
  "original.deleted": "Deleted a kept email",
  "analysis.created": "Examined an email",
  "analysis.deleted": "Deleted an analysis",
  "analysis.expired": "Old analyses were deleted",
  "analysis.exported": "Exported the history",
  "stats.exported": "Exported the dashboard",
  "analysis.judged": "Recorded a verdict",
  "analysis.shared": "Shared an analysis",
  "analysis.unshared": "Stopped sharing an analysis",
  "case.created": "Opened a case",
  "case.renamed": "Renamed a case",
  "case.assigned": "Assigned a case",
  "case.unassigned": "Took a case back",
  "case.status_changed": "Moved a case",
  "case.note_added": "Added a note to a case",
  "case.analysis_added": "Added an analysis to a case",
  "case.analysis_removed": "Removed an analysis from a case",
  "case.shared": "Shared a case",
  "case.unshared": "Stopped sharing a case",
};

export const actionWords = (event: AuditEvent) => ACTIONS[event.action] ?? event.action;

export function detail(event: AuditEvent): string {
  const { before, after, role, count, verdict } = event.details;
  if (before && after) return `${before} to ${after}`.replaceAll("_", " ").toLowerCase();
  if (verdict) return verdict;
  if (count) return `${count} in total`;
  return role ? `as ${role}` : "";
}

/** Who did it. The server clears old results without a person. */
export const actorWords = (event: AuditEvent) =>
  event.actor_name ?? (event.action === "analysis.expired" ? "PhishGuard" : "Not signed in");

/** Somebody was refused. One is normal, and many in a row are worth a look. */
export const isRefusal = (event: AuditEvent) =>
  event.action === "login.failed" || event.action === "second_step.failed";

export const KINDS = [
  { id: "signing-in", label: "Signing in", starts: ["login.", "logout", "second_step.", "password."] },
  { id: "users", label: "Users and settings", starts: ["user.", "settings."] },
  { id: "emails", label: "Emails", starts: ["analysis.", "batch.", "original."] },
  { id: "cases", label: "Cases", starts: ["case."] },
  { id: "indicators", label: "Indicators and domains", starts: ["indicator.", "allowlist."] },
  { id: "exports", label: "Dashboard exports", starts: ["stats."] },
] as const;

/** Without a chosen kind, everything. The address can hold anything that somebody typed. */
export function ofKinds(events: readonly AuditEvent[], chosen: readonly string[]): AuditEvent[] {
  const starts: string[] = KINDS.filter((k) => chosen.includes(k.id)).flatMap((k) => [...k.starts]);
  return events.filter((e) => starts.length === 0 || starts.some((s) => e.action.startsWith(s)));
}

export interface Day {
  key: string;
  /** Any moment of that day. */
  at: Date;
  events: AuditEvent[];
}

/** The entries come newest first and keep their order. Days follow the clock of this computer. */
export function byDay(events: readonly AuditEvent[]): Day[] {
  const days: Day[] = [];
  for (const event of events) {
    const at = new Date(event.at);
    const key = at.toDateString();
    const last = days.at(-1);
    if (last?.key === key) last.events.push(event);
    else days.push({ key, at, events: [event] });
  }
  return days;
}
