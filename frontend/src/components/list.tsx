import { type FormEvent, useId, useState } from "react";
import { PAGE_SIZE, pageOf } from "../features/history/filters";

export function SearchForm({
  label,
  placeholder,
  value,
  onSearch,
}: {
  label: string;
  placeholder: string;
  value: string;
  onSearch: (text: string) => void;
}) {
  const id = useId();
  const search = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onSearch(String(new FormData(event.currentTarget).get("q") ?? "").trim());
  };
  return (
    <form role="search" onSubmit={search} className="sheet flex items-center gap-3 px-4 sm:px-6">
      <label htmlFor={id} className="sr-only">
        {label}
      </label>
      <SearchBox key={value} id={id} initial={value} placeholder={placeholder} />
      <button type="submit" className="min-h-11 shrink-0 font-semibold">
        Search
      </button>
    </form>
  );
}

function SearchBox({
  id,
  initial,
  placeholder,
}: {
  id: string;
  initial: string;
  placeholder: string;
}) {
  const [text, setText] = useState(initial);
  return (
    <input
      id={id}
      name="q"
      type="search"
      maxLength={200}
      autoComplete="off"
      value={text}
      onChange={(e) => setText(e.target.value)}
      placeholder={placeholder}
      className="h-14 min-w-0 flex-1 bg-transparent text-lg placeholder:text-sheet-muted"
    />
  );
}

export function Toggles({
  label,
  options,
  chosen,
  onChange,
}: {
  label: string;
  options: readonly { id: string; label: string }[];
  chosen: readonly string[];
  onChange: (chosen: string[]) => void;
}) {
  const id = useId();
  return (
    <div role="group" aria-labelledby={id}>
      <span id={id} className="text-muted">
        {label}
      </span>
      <div className="-ml-3 flex flex-wrap">
        {options.map((option) => {
          const on = chosen.includes(option.id);
          return (
            <button
              key={option.id}
              type="button"
              aria-pressed={on}
              onClick={() =>
                onChange(on ? chosen.filter((c) => c !== option.id) : [...chosen, option.id])
              }
              className="min-h-11 px-3 text-muted hover:text-ink aria-pressed:bg-sheet aria-pressed:font-medium aria-pressed:text-sheet-ink"
            >
              {option.label}
            </button>
          );
        })}
      </div>
    </div>
  );
}

/** Previous and next. The page number lives in the address, like the filters. */
export function Pager({
  params,
  total,
  onChange,
}: {
  params: URLSearchParams;
  total: number;
  onChange: (params: URLSearchParams) => void;
}) {
  const page = pageOf(params);
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  if (pages <= 1) return null;
  const turn = (to: number) => {
    const next = new URLSearchParams(params);
    next.set("page", String(to));
    onChange(next);
    window.scrollTo(0, 0);
  };
  const style =
    "min-h-11 text-lens hover:underline disabled:text-muted disabled:no-underline";
  return (
    <nav aria-label="Pages of the list" className="mt-6 flex items-center gap-6">
      <button type="button" disabled={page <= 1} onClick={() => turn(page - 1)} className={style}>
        Previous
      </button>
      <span className="text-sm text-muted">
        Page {page} of {pages}
      </span>
      <button type="button" disabled={page >= pages} onClick={() => turn(page + 1)} className={style}>
        Next
      </button>
    </nav>
  );
}
