import type { ReactNode } from "react";

const Bar = ({ className }: { className: string }) => <div className={`bg-raised ${className}`} />;

/** The shape of what is coming, so the page does not jump. It appears only when loading takes a moment. */
export function Loading({ text, children }: { text: string; children: ReactNode }) {
  return (
    <div role="status">
      <span className="sr-only">{text}</span>
      <div aria-hidden className="late">
        {children}
      </div>
    </div>
  );
}

export function LoadingRows({ text, rows = 6 }: { text: string; rows?: number }) {
  return (
    <Loading text={text}>
      <div className="border-t border-line">
        {Array.from({ length: rows }, (_, i) => (
          <div key={i} className="flex h-21 items-center gap-8 border-b border-line">
            <Bar className="h-6 w-20" />
            <div className="flex-1 space-y-2">
              <Bar className="h-4 w-2/3 max-w-96" />
              <Bar className="h-3 w-1/2 max-w-64" />
            </div>
          </div>
        ))}
      </div>
    </Loading>
  );
}

/** A result or a case: a large word, a line, and two columns. */
export function LoadingPage({ text }: { text: string }) {
  return (
    <main className="mx-auto max-w-[1400px] px-4 pt-8 pb-24 sm:px-8">
      <Loading text={text}>
        <Bar className="h-5 w-56" />
        <Bar className="mt-12 h-28 w-80 max-w-full" />
        <Bar className="mt-12 h-12 w-full" />
        <div className="mt-24 grid gap-14 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
          <Bar className="h-96" />
          <Bar className="h-64" />
        </div>
      </Loading>
    </main>
  );
}
