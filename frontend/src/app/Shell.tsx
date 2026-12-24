import { useQuery } from "@tanstack/react-query";
import { LogOut, Menu, PanelLeftClose, PanelLeftOpen, X } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Link, NavLink, useLocation } from "react-router";
import { Messages } from "../components/messages";
import { fetchStatus } from "../features/dashboard/api";
import { Search } from "../features/search/Search";
import type { Me } from "../lib/api";
import { useMedia } from "../lib/media";
import { useTabName } from "../lib/title";
import { EXAMINE, type Page, menuOf, placeOf } from "./pages";
import { useSignOut } from "./session";

const ROLE_NAMES: Record<Me["role"], string> = {
  administrator: "Administrator",
  analyst: "Analyst",
  viewer: "Viewer",
};

/** The menu, the bar with the breadcrumbs, and the page. */
export function Shell({ me, children }: { me: Me; children: ReactNode }) {
  const { pathname } = useLocation();
  const place = placeOf(pathname, me.role);
  useTabName(place.name);
  const [narrow, setNarrow] = useNarrowMenu();
  const roomy = useMedia("(min-width: 80rem)");
  return (
    <div className="lg:flex">
      <a href="#page" className="sr-only z-30 bg-lens px-4 py-3 font-semibold text-bench focus:not-sr-only focus:fixed focus:top-2 focus:left-2">
        Skip to the page
      </a>
      <aside
        className={`sticky top-0 hidden h-dvh shrink-0 overflow-y-auto border-r border-line bg-rail lg:block ${narrow || !roomy ? "w-23" : "w-58"}`}
      >
        <MenuContent
          me={me}
          narrow={narrow || !roomy}
          toggle={
            roomy && (
              <button
                type="button"
                aria-expanded={!narrow}
                onClick={() => setNarrow(!narrow)}
                className={`flex min-h-11 w-full items-center gap-3 text-sm text-muted hover:text-ink ${narrow ? "justify-center" : "px-3"}`}
              >
                {narrow ? <PanelLeftOpen size={17} aria-hidden /> : <PanelLeftClose size={17} aria-hidden />}
                <span className={narrow ? "sr-only" : ""}>{narrow ? "Widen the menu" : "Narrow the menu"}</span>
              </button>
            )
          }
        />
      </aside>
      <div className="min-w-0 flex-1">
        <header className="flex min-h-13 items-center gap-x-4 border-b border-line px-4 sm:px-8">
          <Drawer key={pathname} me={me} />
          <nav aria-label="Breadcrumbs" className="min-w-0 flex-1">
            <ol className="flex items-center text-sm text-muted">
              <li className="hidden sm:block">
                <Link to="/" className="flex min-h-11 items-center hover:text-ink">
                  PhishGuard
                </Link>
              </li>
              {place.parent && (
                <Crumb>
                  <Link to={place.parent.to} className="flex min-h-11 items-center hover:text-ink">
                    {place.parent.name}
                  </Link>
                </Crumb>
              )}
              <Crumb>
                <span aria-current="page" className="truncate font-medium text-ink">
                  {place.name}
                </span>
              </Crumb>
            </ol>
          </nav>
          {me.role === "administrator" && <WorkerState />}
          <Search role={me.role} />
        </header>
        <div id="page" tabIndex={-1} className="outline-none">
          <Messages>{children}</Messages>
        </div>
      </div>
    </div>
  );
}

function Crumb({ children }: { children: ReactNode }) {
  return (
    <li className="flex min-w-0 items-center before:mx-2 before:content-['/'/''] max-sm:first-of-type:before:hidden max-sm:nth-2:before:hidden">
      {children}
    </li>
  );
}

function MenuContent({ me, narrow, toggle }: { me: Me; narrow: boolean; toggle?: ReactNode }) {
  const leave = useSignOut();
  return (
    <div className="flex min-h-full flex-col px-3 py-4">
      <p className={`flex min-h-9 items-center gap-3 font-semibold tracking-[-0.02em] ${narrow ? "justify-center" : "px-2"}`}>
        <Mark />
        <span className={narrow ? "sr-only" : ""}>PhishGuard</span>
      </p>
      <nav aria-label="Pages" className="mt-3">
        {me.role !== "viewer" && (
          <MenuLink
            page={narrow ? { ...EXAMINE, label: "Examine" } : EXAMINE}
            narrow={narrow}
            className={`font-medium text-lens hover:bg-raised aria-[current=page]:bg-raised ${narrow ? "" : "border border-lens"}`}
          />
        )}
        {menuOf(me.role).map((group) => (
          <div key={group.title ?? "top"} className={group.title ? "mt-4" : "mt-3"}>
            {group.title && (
              <h2 id={`menu-${group.title}`} className={narrow ? "sr-only" : "px-2 pb-1 text-[12.5px] text-muted"}>
                {group.title}
              </h2>
            )}
            <ul aria-labelledby={group.title ? `menu-${group.title}` : undefined}>
              {group.pages.map((page) => (
                <li key={page.to}>
                  <MenuLink
                    page={page}
                    narrow={narrow}
                    className="text-muted hover:bg-raised hover:text-ink aria-[current=page]:bg-raised aria-[current=page]:font-medium aria-[current=page]:text-ink aria-[current=page]:shadow-[inset_2px_0_0_var(--color-ink)]"
                  />
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>
      <div className="mt-auto pt-6">
        {toggle}
        <div className="mt-1 border-t border-line pt-2">
          <NavLink
            to="/account"
            aria-label={`Your account, ${me.name}`}
            className={`block min-h-11 py-1.5 hover:bg-raised aria-[current=page]:bg-raised ${narrow ? "text-center" : "px-2"}`}
          >
            <span className="block truncate text-sm">{me.name}</span>
            <span className="block text-[12.5px] text-muted">{narrow ? "Account" : ROLE_NAMES[me.role]}</span>
          </NavLink>
          <button
            type="button"
            disabled={leave.isPending}
            onClick={() => leave.mutate()}
            className={`flex min-h-11 w-full items-center text-muted hover:bg-raised hover:text-ink ${narrow ? "flex-col justify-center gap-1 text-xs" : "gap-3 px-2 text-sm"}`}
          >
            <LogOut size={17} aria-hidden />
            Sign out
          </button>
          {leave.isError && (
            <p role="alert" className="problem text-sm">
              You are still signed in. {leave.error.message}
            </p>
          )}
        </div>
      </div>
    </div>
  );
}

function MenuLink({ page, narrow, className }: { page: Page; narrow: boolean; className: string }) {
  return (
    <NavLink
      to={page.to}
      end={page.to === "/"}
      className={`flex items-center ${narrow ? "min-h-13 flex-col justify-center gap-1 py-1.5 text-center text-xs leading-tight" : "min-h-10 gap-3 px-2 text-sm pointer-coarse:min-h-11"} ${className}`}
    >
      <page.Icon size={17} aria-hidden className="shrink-0" />
      {page.label}
    </NavLink>
  );
}

/** The menu on a small screen. The browser keeps the focus inside, and Escape closes it. */
function Drawer({ me }: { me: Me }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (open) dialog.current?.showModal();
  }, [open]);
  return (
    <div className="-ml-3 lg:hidden">
      <button type="button" aria-label="Menu" onClick={() => setOpen(true)} className="grid size-11 place-items-center">
        <Menu size={20} aria-hidden />
      </button>
      {open && (
        <dialog
          ref={dialog}
          aria-label="Menu"
          onClose={() => setOpen(false)}
          onClick={(e) => {
            // The dark area beside the menu, or the link of the page that is already open.
            const target = e.target as Element;
            if (target === e.currentTarget || target.closest("a")) e.currentTarget.close();
          }}
          className="m-0 h-dvh max-h-none w-72 max-w-[85vw] overflow-y-auto border-r border-line bg-rail text-ink backdrop:bg-black/70"
        >
          <button
            type="button"
            aria-label="Close the menu"
            onClick={() => dialog.current?.close()}
            className="absolute top-3 right-2 grid size-11 place-items-center text-muted hover:text-ink"
          >
            <X size={20} aria-hidden />
          </button>
          <MenuContent me={me} narrow={false} />
        </dialog>
      )}
    </div>
  );
}

/** For administrators, who alone may ask. Without an answer the state is unknown, not "running". */
function WorkerState() {
  const status = useQuery({ queryKey: ["status"], queryFn: fetchStatus, refetchInterval: 60_000 });
  if (status.isPending) return null;
  const running = !status.isError && status.data.worker_running;
  return (
    <p className={`text-[13px] whitespace-nowrap ${running ? "hidden text-muted sm:block" : "problem my-1"}`}>
      {running && <span aria-hidden className="mr-2 inline-block size-1.5 bg-ink align-middle" />}
      <span className="max-sm:sr-only">
        {status.isError ? "Worker state unknown" : running ? "Worker running" : "Worker not running"}
      </span>
      {/* The bar of a phone has no room for the sentence. */}
      {!running && (
        <span aria-hidden className="sm:hidden">
          {status.isError ? "Worker ?" : "Worker off"}
        </span>
      )}
    </p>
  );
}

function Mark() {
  return (
    <svg viewBox="0 0 20 24" width="16" height="19" aria-hidden className="shrink-0">
      <path d="M10 0 0 4v9c0 5 4 9 10 11z" fill="#eceeed" />
      <path d="m10 0 10 4v9c0 5-4 9-10 11z" fill="#7b868f" />
    </svg>
  );
}

const NARROW = "phishguard-narrow-menu";

/** A choice for this browser. Without storage it lasts until the page is closed. */
function useNarrowMenu() {
  const [narrow, setNarrow] = useState(() => {
    try {
      return localStorage.getItem(NARROW) === "1";
    } catch {
      return false;
    }
  });
  const change = (next: boolean) => {
    setNarrow(next);
    try {
      localStorage.setItem(NARROW, next ? "1" : "0");
    } catch {
      // Private windows can refuse.
    }
  };
  return [narrow, change] as const;
}
