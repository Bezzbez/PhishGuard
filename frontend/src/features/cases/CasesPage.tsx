import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { Field, SheetButton, SheetError } from "../../components/form";
import { LoadingRows } from "../../components/Loading";
import { Pager, SearchForm, Toggles } from "../../components/list";
import { type CaseItem, createCase, fetchCases } from "../../lib/api";
import { formatTime } from "../../lib/time";
import { VERDICTS } from "../analysis/evidence";
import { withFilter } from "../history/filters";
import { STATUSES, STATUS_LABEL, caseQuery } from "./cases";

export function CasesPage({ viewer }: { viewer: boolean }) {
  const [params, setParams] = useSearchParams();
  const query = caseQuery(params);
  const cases = useQuery({
    queryKey: ["cases", query],
    queryFn: () => fetchCases(query),
    placeholderData: keepPreviousData,
    refetchOnMount: "always",
  });
  const set = (key: string, values: readonly string[]) => setParams(withFilter(params, key, values));
  const filtered = ["q", "status", "mine"].some((key) => params.get(key));
  const total = cases.data?.total ?? 0;
  return (
    <main className="mx-auto max-w-[1400px] px-4 pt-8 pb-24 sm:px-8">
      <h1 className="page-title">Cases</h1>
      <div className="mt-8 space-y-6">
        <SearchForm
          label="Search title or case number"
          placeholder="Title or case number"
          value={params.get("q") ?? ""}
          onSearch={(text) => set("q", [text])}
        />
        <div className="flex flex-wrap items-end gap-x-8 gap-y-4 text-sm">
          <Toggles
            label="Status"
            options={STATUSES.map((s) => ({ id: s, label: STATUS_LABEL[s] }))}
            chosen={params.getAll("status")}
            onChange={(statuses) => set("status", statuses)}
          />
          {!viewer && (
            <label className="flex min-h-11 items-center gap-2">
              <input
                type="checkbox"
                checked={params.get("mine") === "true"}
                onChange={(e) => set("mine", e.target.checked ? ["true"] : [])}
                className="size-5 accent-lens"
              />
              Assigned to me
            </label>
          )}
        </div>
      </div>
      <div className={viewer ? "mt-10" : "mt-10 grid grid-cols-1 gap-x-16 gap-y-12 lg:grid-cols-[minmax(0,1fr)_22rem]"}>
        <section aria-label="Cases found">
          <p role="status" className="min-h-9 text-muted">
            {!cases.data ? "" : `${total.toLocaleString("en")} ${total === 1 ? "case" : "cases"}`}
          </p>
          {cases.isError && (
            <p role="alert" className="problem">
              {cases.error.message}
            </p>
          )}
          {cases.isPending && <LoadingRows text="Loading the cases…" />}
          {cases.data && cases.data.items.length > 0 && (
            <ol aria-label="Cases" className={`border-t border-line ${cases.isPlaceholderData ? "opacity-50" : ""}`}>
              {cases.data.items.map((item) => (
                <Row key={item.id} item={item} />
              ))}
            </ol>
          )}
          {cases.data && cases.data.items.length === 0 && (
            <div className="border-t border-line py-12">
              <p className="text-2xl font-semibold tracking-[-0.025em]">
                {filtered || total > 0
                  ? "No case matches these filters."
                  : viewer
                    ? "No case is shared with you."
                    : "There is no case yet."}
              </p>
              {filtered || total > 0 ? (
                <button type="button" onClick={() => setParams({})} className="mt-4 min-h-11 text-lens hover:underline">
                  Show everything
                </button>
              ) : (
                <p className="mt-3 max-w-lg text-muted">
                  {viewer
                    ? "Analysts choose what you can read. Emails they share one by one are under Analyses."
                    : "A case groups emails that belong together, with notes, an owner and a status."}
                </p>
              )}
            </div>
          )}
          <Pager params={params} total={total} onChange={setParams} />
        </section>
        {!viewer && <NewCase />}
      </div>
    </main>
  );
}

function Row({ item }: { item: CaseItem }) {
  const risk = item.top_risk ? VERDICTS[item.top_risk] : null;
  return (
    <li className="relative grid gap-x-8 gap-y-1 border-b border-line py-5 hover:bg-raised sm:grid-cols-[4rem_minmax(0,1fr)_auto] sm:items-center">
      <p className="font-mono text-2xl tracking-[-0.04em] text-muted">{item.number}</p>
      <div className="min-w-0">
        <Link to={`/cases/${item.id}`} className="block truncate text-lg font-medium after:absolute after:inset-0">
          {item.title}
        </Link>
        <p className="text-sm text-muted">
          {item.analysis_count === 1 ? "1 email" : `${item.analysis_count} emails`}
          {risk && (
            <>
              , highest risk <span className={risk.color}>{risk.word}</span>
            </>
          )}
        </p>
      </div>
      <p className="text-sm text-muted sm:text-right">
        <span className="font-medium text-ink">{STATUS_LABEL[item.status]}</span>
        <span className="sm:block">
          {" "}
          {item.assignee ? item.assignee.name : "Nobody assigned"},{" "}
          <time dateTime={item.updated_at}>{formatTime(item.updated_at)}</time>
        </span>
      </p>
    </li>
  );
}

function NewCase() {
  const [title, setTitle] = useState("");
  const navigate = useNavigate();
  const client = useQueryClient();
  const add = useMutation({
    mutationFn: () => createCase(title, []),
    onSuccess: (id) => {
      void client.invalidateQueries({ queryKey: ["cases"] });
      void navigate(`/cases/${id}`);
    },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    add.mutate();
  };
  return (
    <form onSubmit={submit} className="sheet space-y-6 self-start p-6 sm:p-8">
      <h2 className="text-2xl font-semibold tracking-[-0.025em]">Open a case</h2>
      <Field
        label="Title"
        required
        maxLength={200}
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        hint="You can also start one from an examined email."
      />
      {add.isError && <SheetError>{add.error.message}</SheetError>}
      <SheetButton busy={add.isPending}>Open the case</SheetButton>
    </form>
  );
}
