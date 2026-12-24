import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useId, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { LoadingRows } from "../../components/Loading";
import { Toggles } from "../../components/list";
import { CATEGORY_NAMES, SIGNS } from "../analysis/evidence";
import { type Rule, type Rules, fetchRules } from "./api";
import { CATEGORIES, type Category, SORTS, chooseRules, decisionWords, disagreed, viewOf } from "./detection";

const number = (n: number) => n.toLocaleString("en");

export function RulesPage() {
  const rules = useQuery({ queryKey: ["rules"], queryFn: fetchRules, refetchOnMount: "always" });
  return (
    <main className="mx-auto max-w-[1400px] px-4 pt-8 pb-24 sm:px-8">
      <h1 className="page-title">Rules</h1>
      <p className="mt-5 max-w-2xl text-muted">
        Everything PhishGuard looks for. A rule that matches adds points, and the points decide the rating. Nobody can
        change the rules here.
      </p>
      {rules.isPending && (
        <div className="mt-12">
          <LoadingRows text="Loading the rules…" />
        </div>
      )}
      {rules.isError && (
        <p role="alert" className="mt-10 problem">
          {rules.error.message}
        </p>
      )}
      {rules.data && (
        <>
          <Scale rules={rules.data} />
          <List data={rules.data} />
        </>
      )}
    </main>
  );
}

/** From points to a rating. */
function Scale({ rules }: { rules: Rules }) {
  const { medium, high, critical } = rules.thresholds;
  const steps = [
    { name: "Low", from: 0, to: medium, fill: "bg-chart-low" },
    { name: "Medium", from: medium, to: high, fill: "bg-chart-medium" },
    { name: "High", from: high, to: critical, fill: "bg-chart-high" },
    { name: "Critical", from: critical, to: 100, fill: "bg-chart-critical" },
  ];
  return (
    <section aria-label="From points to a rating" className="mt-10 grid gap-x-14 gap-y-6 lg:grid-cols-[minmax(0,1fr)_26rem]">
      <ol className="flex gap-0.5">
        {steps.map((s) => (
          <li key={s.name} className="min-w-0" style={{ width: `${s.to - s.from}%` }}>
            <div aria-hidden className={`h-2 ${s.fill}`} />
            <p className="mt-2 text-sm font-medium">{s.name}</p>
            <p className="font-mono text-sm text-muted">
              <span className="sr-only">from </span>
              {s.from}
              <span className="sr-only"> points</span>
            </p>
          </li>
        ))}
      </ol>
      <p className="max-w-prose text-sm text-muted">
        When related rules match together, only the strongest counts in full. Critical also needs strong signs of more
        than one kind. The score counts evidence. It is not a probability.
      </p>
    </section>
  );
}

function List({ data }: { data: Rules }) {
  const [params, setParams] = useSearchParams();
  const counted = data.emails !== null;
  // The address follows a moment later, so typing directly into it would lose letters.
  const [text, setText] = useState(params.get("q") ?? "");
  const view = { ...viewOf(params, counted), text };
  const found = chooseRules(data.rules, view);
  const id = useId();
  const change = (edit: (next: URLSearchParams) => void) => {
    const next = new URLSearchParams(params);
    edit(next);
    setParams(next, { replace: true });
  };
  const most = Math.max(...data.rules.map((r) => r.weight));
  const groups: [Category | null, Rule[]][] =
    view.sort === "category"
      ? CATEGORIES.map((c) => [c, found.filter((r) => r.category === c)])
      : [[null, found]];
  return (
    <>
      <div className="mt-12 flex flex-wrap items-end gap-x-10 gap-y-5">
        <div className="w-full sm:w-80">
          <label htmlFor={id} className="text-muted">
            Find a rule
          </label>
          <input
            id={id}
            type="search"
            maxLength={100}
            autoComplete="off"
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              change((p) => (e.target.value ? p.set("q", e.target.value) : p.delete("q")));
            }}
            placeholder="reply, attachment, bank…"
            className="mt-1 h-11 w-full border border-line bg-raised px-3 placeholder:text-muted"
          />
        </div>
        <Toggles
          label="Looks at"
          options={CATEGORIES.map((c) => ({ id: c, label: CATEGORY_NAMES[c] }))}
          chosen={view.categories}
          onChange={(chosen) =>
            change((p) => {
              p.delete("category");
              for (const c of chosen) p.append("category", c);
            })
          }
        />
        <div>
          <label htmlFor={`${id}-sort`} className="block text-muted">
            Order
          </label>
          <select
            id={`${id}-sort`}
            value={view.sort}
            onChange={(e) => change((p) => p.set("sort", e.target.value))}
            className="mt-1 h-11 border border-line bg-raised px-3"
          >
            {SORTS.filter((s) => counted || s.id === "category" || s.id === "points").map((s) => (
              <option key={s.id} value={s.id}>
                {s.label}
              </option>
            ))}
          </select>
        </div>
      </div>
      <p role="status" className="mt-6 text-sm text-muted">
        {found.length === data.rules.length ? `${found.length} rules` : `${found.length} of ${data.rules.length} rules`},
        version <span className="font-mono">{data.version}</span>
      </p>
      {counted && (
        <p className="mt-2 max-w-3xl text-sm text-muted">
          The counts cover the {number(data.emails ?? 0)} emails that are saved now, also those examined with an earlier
          version. People decide about a whole email, so a disagreement does not prove that a rule was wrong.
        </p>
      )}
      {found.length === 0 && (
        <p className="mt-8 border-t border-line py-12 text-xl font-semibold">No rule matches these filters.</p>
      )}
      {groups.map(
        ([category, rules]) =>
          rules.length > 0 && (
            <section key={category ?? "all"} aria-label={category ? CATEGORY_NAMES[category] : "All rules"} className="mt-10">
              {category && (
                <h2 className="section-title mb-4 flex flex-wrap items-baseline gap-x-4">
                  {CATEGORY_NAMES[category]}
                  <span className="text-sm font-normal tracking-normal text-muted">
                    at most {data.category_limits[category]} points together
                  </span>
                </h2>
              )}
              <ul className="border-b border-line">
                {rules.map((rule) => (
                  <Row key={rule.id} rule={rule} most={most} named={category === null} />
                ))}
              </ul>
            </section>
          ),
      )}
      <p className="mt-12 text-muted">
        How well do these rules work?{" "}
        <Link to="/quality" className="text-lens underline underline-offset-4">
          See the measured detection quality
        </Link>
      </p>
    </>
  );
}

function Row({ rule, most, named }: { rule: Rule; most: number; named: boolean }) {
  const against = disagreed(rule);
  const decided = rule.use ? rule.use.judged - rule.use.unsure : 0;
  return (
    <li>
      <details className="group border-t border-line">
        <summary className="grid list-none grid-cols-[4rem_minmax(0,1fr)_1.25rem] items-start gap-x-4 gap-y-1 py-4 hover:bg-raised sm:grid-cols-[8.5rem_minmax(0,1fr)_1.25rem] sm:gap-x-6 lg:grid-cols-[8.5rem_minmax(0,1fr)_17rem_1.25rem] [&::-webkit-details-marker]:hidden">
          <span>
            <span className="block whitespace-nowrap">
              <span className="font-mono text-lg tabular-nums">{rule.weight}</span>{" "}
              <span className="text-xs text-muted">points</span>
            </span>
            <span aria-hidden className="mt-1 block h-1.5">
              <span className="block h-full bg-ink" style={{ width: `${(rule.weight / most) * 100}%` }} />
            </span>
          </span>
          <span className="min-w-0">
            <span className="block font-medium">{rule.title}</span>
            <span className="mt-0.5 block text-sm text-muted">
              {named && `${CATEGORY_NAMES[rule.category]}. `}
              {rule.description}
            </span>
          </span>
          <span className="col-start-2 row-start-2 text-sm lg:col-start-3 lg:row-start-1">
            {rule.use && (
              <>
                <span className={rule.use.emails === 0 ? "text-muted" : ""}>
                  {rule.use.emails === 0
                    ? "No matches"
                    : `Matched in ${number(rule.use.emails)} ${rule.use.emails === 1 ? "email" : "emails"}`}
                </span>
                {decided > 0 && (
                  <span className="block text-person">
                    {number(decided)} decided, {against === 0 ? "no disagreement" : `${number(against)} disagreed`}
                  </span>
                )}
                {rule.use.unsure > 0 && (
                  <span className="block text-person">{number(rule.use.unsure)} not sure</span>
                )}
              </>
            )}
          </span>
          <span aria-hidden className="col-start-3 row-start-1 text-center text-lens group-open:rotate-45 lg:col-start-4">
            +
          </span>
        </summary>
        <dl className="grid gap-x-10 gap-y-5 pt-4 pb-8 text-sm sm:pl-40 lg:grid-cols-2">
          <Detail name="Harmless reasons">
            {rule.innocent.length > 0 ? rule.innocent.join(" ") : "None that we know of."}
          </Detail>
          <Detail name="What to do">{rule.action}</Detail>
          <Detail name="Strength">
            {SIGNS[rule.severity].text} sign, {rule.weight} points at most
          </Detail>
          {rule.use && rule.use.emails > 0 && <Detail name="What people decided">{decisionWords(rule)}</Detail>}
          <Detail name="Name in reports">
            <span className="font-mono break-all">{rule.id}</span>
          </Detail>
        </dl>
      </details>
    </li>
  );
}

function Detail({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-muted">{name}</dt>
      <dd className="mt-1 max-w-prose">{children}</dd>
    </div>
  );
}
