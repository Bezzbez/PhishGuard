import { Link } from "react-router";

const STEPS = [
  ["Add", "Save a suspicious email as an .eml or .msg file, or copy its text. Do not open its links or files."],
  ["Read", "PhishGuard marks what it finds on the exact words, links and files."],
  ["Decide", "The decision is yours. Low does not mean the email is safe."],
] as const;

/** The dashboard before the first email. */
export function FirstEmail() {
  return (
    <section className="arrive mt-8 grid items-center gap-x-10 gap-y-6 xl:min-h-[36rem] xl:grid-cols-[minmax(0,1fr)_35rem]">
      <Bench />
      <div className="max-w-2xl xl:order-first">
        <h2 className="text-4xl leading-[1.05] font-bold tracking-[-0.045em] sm:text-5xl">No emails examined yet.</h2>
        <p className="mt-4 text-lg text-muted">Examine an email, and this page shows how it was rated and why.</p>
        <Link
          to="/"
          className="mt-6 flex min-h-11 items-center justify-center bg-lens px-5 font-semibold text-bench transition-colors duration-200 hover:bg-ink sm:inline-flex"
        >
          Examine your first email
        </Link>
        <dl className="mt-9 border-t border-line">
          {STEPS.map(([name, text]) => (
            <div key={name} className="grid grid-cols-[5rem_minmax(0,1fr)] border-b border-line py-3 text-[15px]">
              <dt className="font-semibold">{name}</dt>
              <dd>{text}</dd>
            </div>
          ))}
        </dl>
      </div>
    </section>
  );
}

/** A point of the bench, seen from above at an angle. */
const at = (x: number, y: number, down = 0) => `${280 + (x - y) * 0.866},${150 + (x + y) * 0.5 + down}`;
const SIDE = 290;
const DEPTH = 26;
/** Lines of text: how far down the page, from and to, and whether it is the subject. */
const TEXT = [
  [66, 66, 150], [84, 66, 128], [118, 66, 196, "subject"], [146, 66, 222], [164, 66, 206], [182, 66, 222], [218, 66, 160],
] as const;
const MARKS = [[1, 118, 150, 196], [2, 164, 110, 176], [3, 218, 66, 160]] as const;

/** A still drawing: an unlit email, with the places where evidence will be marked. */
function Bench() {
  return (
    <svg viewBox="20 120 520 370" aria-hidden className="w-full max-w-xl justify-self-center">
      <g className="stroke-line">
        <polygon className="fill-rail" points={`${at(0, SIDE)} ${at(SIDE, SIDE)} ${at(SIDE, SIDE, DEPTH)} ${at(0, SIDE, DEPTH)}`} />
        <polygon className="fill-bench" points={`${at(SIDE, 0)} ${at(SIDE, SIDE)} ${at(SIDE, SIDE, DEPTH)} ${at(SIDE, 0, DEPTH)}`} />
        <polygon className="fill-raised" points={`${at(0, 0)} ${at(SIDE, 0)} ${at(SIDE, SIDE)} ${at(0, SIDE)}`} />
      </g>
      <g className="stroke-low" strokeWidth={1.5}>
        <polygon className="fill-bench" points={`${at(48, 40)} ${at(204, 40)} ${at(242, 78)} ${at(242, 250)} ${at(48, 250)}`} />
        <polygon className="fill-raised" points={`${at(204, 40)} ${at(204, 78)} ${at(242, 78)}`} />
      </g>
      {TEXT.map(([y, from, to, subject]) => (
        <polyline key={y} points={`${at(from, y)} ${at(to, y)}`} className="stroke-[#4a545d]" strokeWidth={subject ? 5 : 2.5} />
      ))}
      {MARKS.map(([number, y, from, to]) => {
        const [x = 0, foot = 0] = at(to, y).split(",").map(Number);
        return (
          <g key={number}>
            <polyline points={`${at(from, y)} ${at(to, y)}`} className="stroke-ink" strokeWidth={3} />
            <line x1={x} x2={x} y1={foot} y2={foot - 52} className="stroke-muted" />
            <rect x={x - 11} y={foot - 74} width={22} height={22} className="fill-bench stroke-ink" />
            <text x={x} y={foot - 58.5} textAnchor="middle" className="fill-ink font-mono text-[13px] font-semibold">
              {number}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
