import type { LucideIcon } from "lucide-react";
import {
  ArrowLeftRight,
  ChartColumn,
  Check,
  FileText,
  Gauge,
  Folder,
  List,
  ListChecks,
  Plus,
  SlidersHorizontal,
  User,
  Waypoints,
} from "lucide-react";
import { matchPath } from "react-router";
import type { Me } from "../lib/api";

export type Role = Me["role"];

export interface Page {
  to: string;
  label: string;
  Icon: LucideIcon;
}
export interface Group {
  /** Null for the pages above the first heading. */
  title: string | null;
  pages: Page[];
}

const listName = (role: Role) => (role === "viewer" ? "Analyses" : "History");

const DETECTION: Group = {
  title: "Detection",
  pages: [
    { to: "/rules", label: "Rules", Icon: ListChecks },
    { to: "/quality", label: "Detection quality", Icon: Gauge },
  ],
};

/** The menu of one role. The backend decides who may open what: this only leaves out dead ends. */
export function menuOf(role: Role): Group[] {
  const shared: Page[] = [
    { to: "/cases", label: "Cases", Icon: Folder },
    { to: "/history", label: listName(role), Icon: List },
  ];
  if (role === "viewer") return [{ title: null, pages: shared }, DETECTION];
  const groups: Group[] = [
    { title: null, pages: [{ to: "/dashboard", label: "Dashboard", Icon: ChartColumn }] },
    {
      title: "Investigate",
      pages: [
        ...shared,
        { to: "/disagreements", label: "Disagreements", Icon: ArrowLeftRight },
        { to: "/indicators", label: "Indicators", Icon: Waypoints },
        { to: "/allowlist", label: "Trusted domains", Icon: Check },
      ],
    },
    DETECTION,
  ];
  if (role === "administrator") {
    groups.push({
      title: "Administer",
      pages: [
        { to: "/users", label: "Users", Icon: User },
        { to: "/audit", label: "Audit log", Icon: FileText },
        { to: "/settings", label: "Settings", Icon: SlidersHorizontal },
      ],
    });
  }
  return groups;
}

export const EXAMINE: Page = { to: "/", label: "Examine an email", Icon: Plus };

export interface Place {
  name: string;
  /** The list that this page belongs to. */
  parent?: { to: string; name: string };
}

/** The stable name of a page, for the breadcrumbs and the browser tab. */
export function placeOf(pathname: string, role: Role): Place {
  const page = [EXAMINE, ...menuOf(role).flatMap((g) => g.pages)].find((p) => matchPath(p.to, pathname));
  if (page) return { name: page.label };
  if (matchPath("/account", pathname)) return { name: "Your account" };
  if (matchPath("/analyses/:id", pathname)) {
    return { name: "Result", parent: { to: "/history", name: listName(role) } };
  }
  if (matchPath("/cases/:id", pathname)) {
    return { name: "Case", parent: { to: "/cases", name: "Cases" } };
  }
  if (role !== "viewer" && matchPath("/batches/:id", pathname)) {
    return { name: "Batch", parent: { to: EXAMINE.to, name: EXAMINE.label } };
  }
  return { name: "Page not found" };
}
