import { type InputHTMLAttributes, type ReactNode, useId } from "react";
import { useTabName } from "../lib/title";
import { GlassShield } from "./shield/GlassShield";

/** A labelled input for the light sheet. */
export function Field({
  label,
  hint,
  ...input
}: { label: string; hint?: string } & InputHTMLAttributes<HTMLInputElement>) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="block font-medium">
        {label}
      </label>
      <input
        id={id}
        aria-describedby={hint ? `${id}-hint` : undefined}
        className="mt-1 h-12 w-full border-b-2 border-sheet-ink bg-transparent text-base outline-offset-2"
        {...input}
      />
      {hint && (
        <p id={`${id}-hint`} className="mt-2 text-sm text-sheet-muted">
          {hint}
        </p>
      )}
    </div>
  );
}

export function SheetButton({ busy, children }: { busy: boolean; children: ReactNode }) {
  return (
    <button
      type="submit"
      disabled={busy}
      className="min-h-12 bg-sheet-ink px-6 font-medium text-sheet disabled:opacity-60"
    >
      {children}
    </button>
  );
}

export function SheetError({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="problem">
      {children}
    </p>
  );
}

/** The signed-out pages: the lit sheet, and beside it the glass shield where there is room. */
export function SheetPage({ title, children }: { title: string; children: ReactNode }) {
  useTabName(title.replace(/\.$/, ""));
  return (
    <div className="grid min-h-screen lg:grid-cols-[minmax(0,1fr)_minmax(0,36rem)]">
      <main className="flex flex-col px-4 py-6 sm:px-10 lg:order-2 lg:border-l lg:border-line lg:bg-rail">
        <p className="font-semibold tracking-[-0.02em]">PhishGuard</p>
        <div className="mx-auto my-auto w-full max-w-md py-8">
          <h1 className="page-title">{title}</h1>
          <div className="sheet mt-6 p-6 sm:p-8">{children}</div>
        </div>
      </main>
      <div className="hidden place-items-center overflow-hidden lg:grid">
        <GlassShield className="aspect-square w-[min(88%,82vh,46rem)]" />
      </div>
    </div>
  );
}
