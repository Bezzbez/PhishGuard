import { type ReactNode, useRef, useState } from "react";

/** A list that only changes something after its button. The arrow keys can browse it safely. */
export function Choice({
  value,
  busy,
  locked = false,
  save,
  onSave,
  className = "",
  children,
  ...names
}: {
  value: string;
  busy: boolean;
  locked?: boolean;
  /** The text of the button, and its full name when several are on the page. */
  save: (chosen: string) => { text: string; name?: string };
  onSave: (chosen: string) => void;
  className?: string;
  children: ReactNode;
  "aria-label"?: string;
  "aria-labelledby"?: string;
}) {
  const [chosen, setChosen] = useState<string | null>(null);
  const list = useRef<HTMLSelectElement>(null);
  // Back at the saved value, or the server has accepted the new one.
  if (chosen === value) setChosen(null);
  const button = chosen === null ? null : save(chosen);
  return (
    <>
      <select
        {...names}
        ref={list}
        value={chosen ?? value}
        disabled={locked}
        onChange={(e) => setChosen(e.target.value)}
        className={`h-11 border border-line bg-raised px-3 disabled:text-muted ${className}`}
      >
        {children}
      </select>
      {button && chosen !== null && !locked && (
        <button
          type="button"
          aria-label={button.name}
          disabled={busy}
          onClick={() => {
            // The button disappears afterwards, and the keyboard needs a place to go on.
            list.current?.focus();
            onSave(chosen);
          }}
          className="min-h-11 max-w-full truncate bg-lens px-4 text-sm font-semibold text-bench hover:bg-ink disabled:opacity-60"
        >
          {button.text}
        </button>
      )}
    </>
  );
}
