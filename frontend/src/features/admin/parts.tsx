import type { ReactNode } from "react";

/** One setting: what it is and how it stands now on the left, the form on the right. */
export function Setting({
  id,
  title,
  now,
  explains,
  children,
}: {
  id: string;
  title: string;
  /** The saved state, not what is typed in the form. */
  now: string;
  explains: ReactNode;
  children: ReactNode;
}) {
  return (
    <section
      aria-labelledby={id}
      className="grid gap-x-16 gap-y-8 border-t border-line py-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,28rem)]"
    >
      <div>
        <h2 id={id} className="section-title">
          {title}
        </h2>
        <p className="mt-2 font-medium">
          <span className="font-normal text-muted">Now: </span>
          {now}
        </p>
        <div className="mt-5 max-w-prose space-y-4 text-muted">{explains}</div>
      </div>
      {children}
    </section>
  );
}

/** Something to know before turning a setting on. */
export function Risk({ children }: { children: ReactNode }) {
  return (
    <p className="border-l-2 border-ink pl-4">
      <strong className="font-semibold text-ink">The risk:</strong> {children}
    </p>
  );
}

export function SheetCheckbox({
  checked,
  onChange,
  children,
}: {
  checked: boolean;
  onChange: (on: boolean) => void;
  children: ReactNode;
}) {
  return (
    <label className="flex min-h-11 items-center gap-3 text-lg font-medium">
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className="size-6 shrink-0 accent-sheet-ink"
      />
      {children}
    </label>
  );
}

/** What happened to the change: nothing yet, not saved, or saved. */
export function Saved({ changed, children }: { changed: boolean; children: ReactNode }) {
  return (
    <>
      <p role="status" className="done">
        {children}
      </p>
      {changed && <p className="text-sm text-sheet-muted">Not saved yet</p>}
    </>
  );
}
