import { Check, CircleDashed, CircleSlash } from "lucide-react";
import { useMemo } from "react";
import { Shield } from "../../components/shield/Shield";
import { type Side, lightsOf } from "../../components/shield/facets";
import { CopyButton, Disclosure } from "../../components/ui";
import type { AnalysisResult, AuthStatus } from "../../lib/api";
import { CATEGORY_NAMES } from "./evidence";

const STATE = {
  checked: { label: "Checked", Icon: Check, color: "text-ink" },
  partial: { label: "Partly checked", Icon: CircleDashed, color: "text-medium" },
  not_checked: { label: "Not checked", Icon: CircleSlash, color: "text-muted" },
} as const;

const STATUS: Record<AuthStatus, string> = {
  PASS: "valid",
  FAIL: "does not match",
  SOFTFAIL: "soft fail",
  NEUTRAL: "matches, with a doubt",
  NONE: "none",
  TEMPERROR: "key not reachable",
  PERMERROR: "not usable",
  UNKNOWN: "unknown",
  NOT_CHECKED: "not checked",
};

/** Where the name of each side goes around the shield. */
const AROUND: Record<Side, string> = {
  sender: "top-4 left-0",
  authentication: "top-4 right-0",
  attachments: "top-1/2 left-0",
  urls: "top-1/2 right-0",
  content: "bottom-0 left-1/2 -translate-x-1/2",
};

function CheckShield({ result }: { result: AnalysisResult }) {
  const lights = useMemo(() => lightsOf(result), [result]);
  return (
    <div className="mx-auto w-full max-w-88">
      <div aria-hidden className="relative h-72">
        <Shield lights={lights} className="mx-auto h-64 w-60" />
        {result.checks.map((c) => (
          <span key={c.category} className={`absolute text-xs text-muted ${AROUND[c.category]}`}>
            {CATEGORY_NAMES[c.category]}
          </span>
        ))}
      </div>
      <p className="mt-3 text-sm text-muted">
        Each side of the shield is one check. Red and yellow sides have a strong or moderate
        finding, and dark sides were not checked.
      </p>
    </div>
  );
}

export function Coverage({ result }: { result: AnalysisResult }) {
  const auth = result.authentication;
  const notes = [...result.warnings, ...result.limitations];
  const scored = result.category_scores.filter((c) => c.points > 0);
  return (
    <section className="mt-20">
      <h2 className="text-3xl font-semibold tracking-[-0.03em] sm:text-4xl">
        What was checked, and what was not
      </h2>
      <div className="mt-8 grid grid-cols-1 gap-x-14 gap-y-10 lg:grid-cols-[20rem_minmax(0,1fr)] xl:grid-cols-[22rem_minmax(0,1fr)_minmax(0,1fr)]">
        <CheckShield result={result} />
        <table className="w-full self-start text-left">
          <caption className="sr-only">What was checked</caption>
          <tbody>
            {result.checks.map((check) => {
              const { label, Icon, color } = STATE[check.state];
              return (
                <tr key={check.category} className="border-b border-line align-top">
                  <th scope="row" className="py-3 pr-4 font-medium">
                    {CATEGORY_NAMES[check.category]}
                  </th>
                  <td className="py-3">
                    <span className={`inline-flex items-center gap-2 ${color}`}>
                      <Icon size={16} aria-hidden />
                      {label}
                    </span>
                    <span className="block text-sm text-muted">{check.note}</span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {notes.length > 0 && (
          <ul className="space-y-3 text-muted lg:col-start-2 xl:col-start-3">
            {notes.map((n) => (
              <li key={n.code} className="max-w-prose">
                {n.message}
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="mt-14 border-b border-line">
        {result.input_type === "email" && (
          <Disclosure
            title="Authentication"
            summary={
              auth.signatures.length > 0
                ? `DKIM signature checked: ${STATUS[auth.verified_dkim]}`
                : auth.reported.length > 0
                  ? auth.reported_trusted
                    ? `Reported by ${auth.reporting_server || "an unnamed server"}, not verified`
                    : "Not checked. The email carries results, but anyone can write them"
                  : "Nothing was verified"
            }
          >
            {auth.signatures.length > 0 && (
              <>
                <h3 className="mb-2 text-sm font-medium">Verified by PhishGuard</h3>
                <ul className="mb-6 max-w-prose space-y-3 text-sm">
                  {auth.signatures.map((s, i) => (
                    <li key={i}>
                      <p className="font-mono break-words">
                        DKIM {STATUS[s.status]}
                        {s.domain && `, signed by ${s.domain}`}
                      </p>
                      {s.status === "PASS" && !s.aligned && (
                        <p>The signing domain is not the domain in the From address.</p>
                      )}
                      <p className="text-muted">{s.note}</p>
                    </li>
                  ))}
                </ul>
              </>
            )}
            {auth.reported.length > 0 && (
              <h3 className="mb-2 text-sm font-medium">
                {auth.reported_trusted ? "Reported by your mail server" : "Not checked"}
              </h3>
            )}
            {auth.reported.length > 0 && (
              <dl className="mb-5 space-y-2 font-mono text-sm">
                {auth.reported.map((r, i) => (
                  <div key={i} className="flex flex-wrap gap-x-4">
                    <dt className="w-16">{r.method}</dt>
                    <dd className="break-words">
                      {auth.reported_trusted ? (
                        <>
                          {r.status} <span className="text-muted">{r.detail}</span>
                        </>
                      ) : (
                        <>
                          Not checked{" "}
                          <span className="text-muted">
                            The email itself claims “{r.status.toLowerCase()}”. {r.detail}
                          </span>
                        </>
                      )}
                    </dd>
                  </div>
                ))}
              </dl>
            )}
            <ul className="max-w-prose space-y-2 text-sm text-muted">
              {auth.notes.map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ul>
          </Disclosure>
        )}
        <Disclosure
          title="Points by category"
          summary={
            scored.map((c) => `${CATEGORY_NAMES[c.category]} ${Math.round(c.points)}`).join(", ") || "None"
          }
        >
          <ul className="max-w-md space-y-2 text-sm">
            {result.category_scores.map((c) => (
              <li key={c.category} className="flex justify-between">
                {CATEGORY_NAMES[c.category]}
                <span className="font-mono">
                  {c.points} <span className="text-muted">of at most {c.cap}</span>
                </span>
              </li>
            ))}
          </ul>
        </Disclosure>
        <Disclosure
          title="Technical details"
          summary={`Rules ${result.versions.rules_config}, engine ${result.versions.engine}`}
        >
          <p className="font-mono text-sm break-all">SHA-256 {result.sha256}</p>
          <p className="mt-1 text-sm text-muted">
            {result.size.toLocaleString("en")} bytes. Machine learning is not available in this
            version.
          </p>
          <CopyButton text={result.sha256} label="Copy the SHA-256" />
        </Disclosure>
      </div>
    </section>
  );
}
