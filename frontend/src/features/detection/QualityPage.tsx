import { useQuery } from "@tanstack/react-query";
import { Check, CircleDashed, X } from "lucide-react";
import type { ReactNode } from "react";
import { Loading } from "../../components/Loading";
import { VERDICTS } from "../analysis/evidence";
import { STACK } from "../dashboard/dashboard";
import { type Measured, type Quality, type QualityTest, type Requirement, fetchQuality } from "./api";
import { compare, countWords, percent, rangeWords, shareOf } from "./detection";

const number = (n: number) => n.toLocaleString("en");
const day = new Intl.DateTimeFormat("en-GB", { dateStyle: "long", timeZone: "UTC" });

export function QualityPage() {
  const quality = useQuery({ queryKey: ["quality"], queryFn: fetchQuality });
  return (
    <main className="mx-auto max-w-[1400px] px-4 pt-8 pb-24 sm:px-8">
      <h1 className="page-title">Detection quality</h1>
      <p className="mt-5 max-w-2xl text-muted">
        How often the rules were right about emails whose answer was known. These emails come from public collections,
        not from your mailboxes, so your own results can be better or worse.
      </p>
      {quality.isPending && (
        <Loading text="Loading the results…">
          <div className="mt-12 grid gap-14 lg:grid-cols-2">
            <div className="h-72 bg-raised" />
            <div className="h-72 bg-raised" />
          </div>
        </Loading>
      )}
      {quality.isError && (
        <p role="alert" className="mt-10 problem">
          {quality.error.message}
        </p>
      )}
      {quality.data && <Results quality={quality.data} />}
    </main>
  );
}

function Results({ quality }: { quality: Quality }) {
  const phishing = quality.tests.filter((t) => t.kind === "phishing");
  const normal = quality.tests.filter((t) => t.kind === "normal");
  const [newest] = phishing;
  const [harmless] = normal;
  const { recall, false_alarms } = quality.targets;
  return (
    <>
      {!quality.current_measured && (
        <p role="note" className="mt-8 max-w-3xl border-l-2 border-ink pl-4">
          The rules in use now, version <span className="font-mono">{quality.current_rules}</span>, have not been
          measured on real emails yet. All numbers below belong to earlier versions.
        </p>
      )}
      <div className="mt-12 grid gap-x-14 gap-y-12 lg:grid-cols-2">
        {newest && (
          <Headline title="Phishing that was flagged" test={newest} target={recall} atLeast goal={`at least ${percent(recall)}`} />
        )}
        {harmless && (
          <Headline
            title="Normal emails flagged by mistake"
            test={harmless}
            target={false_alarms}
            atLeast={false}
            goal={`at most ${percent(false_alarms)}`}
          />
        )}
      </div>
      {newest && <Ratings quality={quality} test={newest} />}
      <section className="mt-20">
        <h2 className="section-title">All tests</h2>
        <p className="mt-3 max-w-3xl text-muted">
          The dot is the measured share. The line around it is the range in which the real value probably lies, if the
          emails were typical. A filled dot means that nobody had used the emails to write the rules, which makes the
          test more honest.
        </p>
        <Group title="Phishing that was flagged" goal={`at least ${percent(recall)}`} tests={phishing} target={recall} scale={1} />
        <Group
          title="The newest phishing test by language"
          goal={`at least ${percent(recall)}`}
          tests={quality.languages}
          target={recall}
          scale={1}
        />
        <Group
          title="Normal emails flagged by mistake"
          goal={`at most ${percent(false_alarms)}, on an enlarged scale`}
          tests={normal}
          target={false_alarms}
          scale={Math.max(false_alarms, ...normal.map((t) => t.interval[1])) * 1.15}
        />
      </section>
      <Decision decision={quality.decision} />
    </>
  );
}

const VERDICT_ON_TARGET = {
  met: "Target met for these emails",
  unclear: "Too few emails to say whether the target is met",
  missed: "Target missed",
};

function Headline({
  title,
  test,
  target,
  atLeast,
  goal,
}: {
  title: string;
  test: QualityTest;
  target: number;
  atLeast: boolean;
  goal: string;
}) {
  return (
    <section aria-label={title} className="border-t border-line pt-5">
      <h2 className="font-medium">{title}</h2>
      <p className="mt-4 text-7xl font-semibold tracking-[-0.05em] tabular-nums sm:text-8xl">{percent(shareOf(test))}</p>
      <p className="mt-4 text-lg">
        {countWords(test)} emails. Target: {goal}.
      </p>
      <p className="mt-1 font-medium">{VERDICT_ON_TARGET[compare(test, target, atLeast)]}.</p>
      <p className="mt-3 max-w-prose text-sm text-muted">
        {test.name}, rules version <span className="font-mono">{test.rules_version}</span>. {test.about}
      </p>
    </section>
  );
}

/** What people would have seen for the phishing emails of the newest test. */
function Ratings({ quality, test }: { quality: Quality; test: QualityTest }) {
  const parts = STACK.map((s) => ({ ...s, count: quality.ratings[s.risk] ?? 0 })).filter((s) => s.count > 0);
  const low = quality.ratings.LOW ?? 0;
  return (
    <section aria-labelledby="ratings" className="mt-16">
      <h2 id="ratings" className="section-title">
        {number(low)} of these {number(test.emails)} phishing emails were rated Low
      </h2>
      <p className="mt-3 max-w-3xl text-muted">
        That is why Low never means safe. Use PhishGuard as a second look beside your mail filter, not as the only one,
        and read the evidence before you decide.
      </p>
      <div aria-hidden className="mt-7 flex h-9 gap-0.5">
        {parts.map((s) => (
          <div key={s.risk} className={`min-w-0.5 ${s.fill}`} style={{ flexGrow: s.count, flexBasis: 0 }} />
        ))}
      </div>
      <ul className="mt-4 flex flex-wrap gap-x-10 gap-y-3">
        {parts.map((s) => (
          <li key={s.risk} className="flex items-baseline gap-2.5">
            <span aria-hidden className={`size-2.5 self-center ${s.fill}`} />
            {VERDICTS[s.risk].word}
            <span className="font-mono tabular-nums">{number(s.count)}</span>
            <span className="text-sm text-muted">{percent(s.count / test.emails)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Group({
  title,
  goal,
  tests,
  target,
  scale,
}: {
  title: string;
  goal: string;
  tests: readonly (Measured | QualityTest)[];
  target: number;
  scale: number;
}) {
  return (
    <section aria-label={title} className="mt-12">
      <div className="flex flex-wrap items-baseline justify-between gap-x-8 gap-y-1 pb-3">
        <h3 className="font-medium">{title}</h3>
        <p className="text-sm text-muted">Dashed line: target, {goal}</p>
      </div>
      <ul className="border-b border-line">
        {tests.map((t) => (
          <li
            key={t.name}
            className="grid gap-x-10 gap-y-3 border-t border-line py-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)_12rem] lg:items-center"
          >
            <div>
              <p className="font-medium">{t.name}</p>
              {"about" in t && (
                <p className="mt-1 max-w-prose text-sm text-muted">
                  {t.about} Rules <span className="font-mono">{t.rules_version}</span>.
                </p>
              )}
            </div>
            <Track of={t} target={target} scale={scale} filled={!("independent" in t) || t.independent} />
            <p className="flex flex-wrap items-baseline gap-x-3 lg:block">
              <span className="text-2xl font-semibold tracking-[-0.03em] tabular-nums">{percent(shareOf(t))}</span>
              <span className="text-sm lg:block">{countWords(t)}</span>
              <span className="text-sm text-muted lg:block">Range {rangeWords(t)}</span>
            </p>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** The numbers beside it say the same. */
function Track({ of, target, scale, filled }: { of: Measured; target: number; scale: number; filled: boolean }) {
  const at = (share: number) => `${(share / scale) * 100}%`;
  const [low, high] = of.interval;
  return (
    <div aria-hidden className="relative mx-2 h-7">
      <div className="absolute inset-x-0 top-1/2 h-px bg-line" />
      <div className="absolute inset-y-0 border-l border-dashed border-ink" style={{ left: at(target) }} />
      <div className="absolute top-1/2 h-1 -translate-y-1/2 bg-muted" style={{ left: at(low), width: at(high - low) }} />
      <div
        className={`absolute top-1/2 size-3.5 -translate-1/2 rounded-full border-2 border-ink ring-2 ring-bench ${filled ? "bg-ink" : "bg-bench"}`}
        style={{ left: at(shareOf(of)) }}
      />
    </div>
  );
}

const MET = {
  yes: { word: "Yes", Icon: Check },
  partly: { word: "Partly", Icon: CircleDashed },
  no: { word: "Not yet", Icon: X },
};

function Decision({ decision }: { decision: Quality["decision"] }) {
  return (
    <section aria-labelledby="decision" className="mt-24 border-t border-ink pt-8">
      <h2 id="decision">
        <span className="block text-sm text-muted">Machine learning, decided on {day.format(new Date(decision.decided_on))}</span>
        <span className="mt-3 block text-6xl font-semibold tracking-[-0.05em] sm:text-7xl">{decision.go ? "GO" : "NO-GO"}</span>
        <span className="mt-4 block text-xl font-medium">{decision.subject}</span>
      </h2>
      <p className="mt-3 max-w-3xl text-muted">{decision.meaning}</p>
      <div className="mt-12 grid gap-x-14 gap-y-14 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <section aria-labelledby="reasons">
          <h3 id="reasons" className="section-title">
            Why
          </h3>
          <ol className="mt-5 border-b border-line">
            {decision.reasons.map((r, i) => (
              <li key={r.title} className="grid grid-cols-[2rem_minmax(0,1fr)] border-t border-line py-5">
                <span aria-hidden className="font-mono text-muted">
                  {i + 1}
                </span>
                <div>
                  <p className="font-medium">{r.title}</p>
                  <p className="mt-1 max-w-prose text-sm text-muted">{r.text}</p>
                </div>
              </li>
            ))}
          </ol>
        </section>
        <section aria-labelledby="needs">
          <h3 id="needs" className="section-title">
            What would change it
          </h3>
          <ul className="mt-5 border-b border-line">
            {decision.requirements.map((r) => (
              <Need key={r.need} met={r.met} today={r.today}>
                {r.need}
              </Need>
            ))}
          </ul>
        </section>
      </div>
    </section>
  );
}

function Need({ met, today, children }: { met: Requirement["met"]; today: string; children: ReactNode }) {
  const { word, Icon } = MET[met];
  return (
    <li className="grid grid-cols-[6.5rem_minmax(0,1fr)] gap-x-4 border-t border-line py-4">
      <span className={`flex items-center gap-2 self-start text-sm font-medium ${met === "yes" ? "" : "text-muted"}`}>
        <Icon size={16} aria-hidden />
        {word}
      </span>
      <div>
        <p>{children}</p>
        <p className="mt-0.5 text-sm text-muted">Today: {today}</p>
      </div>
    </li>
  );
}
