import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";
import { LoadingRows } from "../../components/Loading";
import { Pager, SearchForm, Toggles } from "../../components/list";
import { exportUrl, fetchHistory } from "../../lib/api";
import { VERDICTS } from "../analysis/evidence";
import { PreviewRows, WithPreview, usePreview } from "../analysis/preview";
import { RISKS, filterQuery, listQuery, withFilter } from "./filters";

export function HistoryPage({ viewer }: { viewer: boolean }) {
  // The filters live in the address, so Back, reload and bookmarks keep them.
  const [params, setParams] = useSearchParams();
  const query = listQuery(params);
  const history = useQuery({
    queryKey: ["history", query],
    queryFn: () => fetchHistory(query),
    placeholderData: keepPreviousData,
    // Colleagues add analyses too.
    refetchOnMount: "always",
  });
  const filters = filterQuery(params);
  const total = history.data?.total ?? 0;
  const preview = usePreview(history.data?.items ?? []);
  // Another list: the open email may not be part of it.
  const change = (next: URLSearchParams) => {
    next.delete("open");
    setParams(next);
  };
  const set = (key: string, values: readonly string[]) => change(withFilter(params, key, values));

  return (
    <WithPreview preview={preview} beside>
      <main className="mx-auto w-full max-w-[1400px] px-4 pt-8 pb-24 sm:px-8">
        <h1 className="page-title">
          {viewer ? "Analyses" : "History"}
        </h1>
        <Filters viewer={viewer} params={params} onChange={set} />

        <div className="mt-10 flex min-h-11 flex-wrap items-center justify-between gap-x-6">
          <p role="status" className="text-muted">
            {!history.data
              ? ""
              : `${total.toLocaleString("en")} ${total === 1 ? "analysis" : "analyses"}`}
          </p>
          {!viewer && (
            <div className="flex flex-wrap gap-x-6 text-sm text-lens">
              <Link to="/disagreements" className="flex min-h-11 items-center hover:underline">
                Where analysts disagreed
              </Link>
              {total > 0 && (
                <a
                  href={exportUrl(filters.toString())}
                  download
                  className="flex min-h-11 items-center hover:underline"
                >
                  Export this list as CSV
                </a>
              )}
            </div>
          )}
        </div>
        {history.isError && (
          <p role="alert" className="problem">
            {history.error.message}
          </p>
        )}
        {history.isPending && <LoadingRows text="Loading the history…" />}
        {history.data && history.data.items.length > 0 && (
          <PreviewRows preview={preview} label="Analyses" faded={history.isPlaceholderData} />
        )}
        {history.data && history.data.items.length === 0 && (
          <Empty
            text={
              total > 0
                ? "This page is past the end of the list."
                : filters.size > 0
                  ? "No analysis matches these filters."
                  : viewer
                    ? "Nothing is shared with you."
                    : "Nothing has been examined yet."
            }
            viewer={viewer}
            onClear={total > 0 || filters.size > 0 ? () => setParams({}) : null}
          />
        )}
        <Pager params={params} total={total} onChange={change} />
      </main>
    </WithPreview>
  );
}

function Filters({
  viewer,
  params,
  onChange,
}: {
  viewer: boolean;
  params: URLSearchParams;
  onChange: (key: string, values: readonly string[]) => void;
}) {
  const box = "h-11 border-b border-muted bg-transparent text-base sm:text-sm";
  return (
    <div className="mt-8 space-y-6">
      <SearchForm
        label="Search subject, sender, file name or domain"
        placeholder="Subject, sender, file or domain"
        value={params.get("q") ?? ""}
        onSearch={(text) => onChange("q", [text])}
      />
      <div className="flex flex-wrap items-end gap-x-8 gap-y-4 text-sm">
        <Toggles
          label="Verdict"
          options={RISKS.map((risk) => ({ id: risk, label: VERDICTS[risk].word }))}
          chosen={params.getAll("risk")}
          onChange={(risks) => onChange("risk", risks)}
        />
        {(["first_day", "last_day"] as const).map((key) => (
          <label key={key} className="text-muted">
            {key === "first_day" ? "From (UTC)" : "Until (UTC)"}
            <input
              type="date"
              value={params.get(key) ?? ""}
              onChange={(e) => onChange(key, [e.target.value])}
              className={`${box} block text-ink`}
            />
          </label>
        ))}
        <label className="text-muted">
          Order
          <select
            value={params.get("sort") ?? "newest"}
            onChange={(e) => onChange("sort", [e.target.value])}
            className={`${box} block bg-bench text-ink`}
          >
            <option value="newest">Newest first</option>
            <option value="oldest">Oldest first</option>
            <option value="score">Highest score first</option>
          </select>
        </label>
        {!viewer && (
          <label className="flex min-h-11 items-center gap-2">
            <input
              type="checkbox"
              checked={params.get("mine") === "true"}
              onChange={(e) => onChange("mine", e.target.checked ? ["true"] : [])}
              className="size-5 accent-lens"
            />
            Only mine
          </label>
        )}
      </div>
    </div>
  );
}

function Empty({
  text,
  viewer,
  onClear,
}: {
  text: string;
  viewer: boolean;
  onClear: (() => void) | null;
}) {
  const style = "mt-4 inline-flex min-h-11 items-center text-lens hover:underline";
  return (
    <div className="border-t border-line py-12">
      <p className="text-2xl font-semibold tracking-[-0.025em]">{text}</p>
      {onClear ? (
        <button type="button" onClick={onClear} className={style}>
          Show everything
        </button>
      ) : (
        !viewer && (
          <Link to="/" className={style}>
            Examine an email
          </Link>
        )
      )}
    </div>
  );
}
