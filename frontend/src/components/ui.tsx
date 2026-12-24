import { Check, Copy, Trash2, TriangleAlert } from "lucide-react";
import { type ButtonHTMLAttributes, type ReactNode, useEffect, useState } from "react";

export function CopyButton({ text, label }: { text: string; label: string }) {
  const [state, setState] = useState<"idle" | "done" | "failed">("idle");
  useEffect(() => {
    if (state === "idle") return;
    const timer = setTimeout(() => setState("idle"), 2000);
    return () => clearTimeout(timer);
  }, [state]);
  const copy = () =>
    navigator.clipboard.writeText(text).then(
      () => setState("done"),
      () => setState("failed"),
    );
  const Icon = state === "done" ? Check : Copy;
  return (
    <button
      type="button"
      onClick={() => void copy()}
      className="inline-flex min-h-9 items-center gap-2 text-sm text-lens hover:underline"
    >
      <Icon size={15} aria-hidden />
      <span aria-live="polite">
        {state === "done" ? "Copied" : state === "failed" ? "Could not copy" : label}
      </span>
    </button>
  );
}

export function Disclosure({
  title,
  summary,
  children,
}: {
  title: string;
  summary: string;
  children: ReactNode;
}) {
  return (
    <details className="group border-t border-line">
      <summary className="flex min-h-14 list-none flex-wrap items-baseline gap-x-6 gap-y-1 py-4 [&::-webkit-details-marker]:hidden">
        <span className="w-44 font-medium">{title}</span>
        <span className="min-w-0 flex-1 text-sm text-muted">{summary}</span>
        <span aria-hidden className="text-lens group-open:rotate-45">
          +
        </span>
      </summary>
      <div className="pb-8 md:pl-50">{children}</div>
    </details>
  );
}

/** Asks for a step that cannot be undone, or takes it (`confirms`). No rating color: see styles.css. */
export function DangerButton({
  confirms = false,
  deletes = true,
  children,
  ...button
}: { confirms?: boolean; deletes?: boolean } & ButtonHTMLAttributes<HTMLButtonElement>) {
  const Icon = deletes ? Trash2 : TriangleAlert;
  return (
    <button
      type="button"
      {...button}
      className={`inline-flex min-h-11 items-center gap-2 border px-3 text-left text-sm font-medium disabled:opacity-60 ${
        confirms ? "border-ink bg-ink text-bench hover:bg-sheet-line" : "border-line text-ink hover:border-ink"
      }`}
    >
      <Icon size={15} aria-hidden className="shrink-0" />
      {children}
    </button>
  );
}
