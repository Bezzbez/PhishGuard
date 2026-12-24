import { type CSSProperties, useLayoutEffect, useRef, useState } from "react";

interface Line {
  d: string;
  x: number;
  y: number;
}

/** From the words of a finding to its note, or null when one of them is not on the page. */
function lineOf(box: Element, id: string): Line | null {
  const note = box.querySelector(`[data-note="${id}"]`);
  const mark = box.querySelector(`[data-rules~="${id}"]`);
  if (!note || !mark || window.innerWidth < 1024) return null;
  const origin = box.getBoundingClientRect();
  const from = mark.getClientRects()[0] ?? mark.getBoundingClientRect();
  const to = note.getBoundingClientRect();
  const sheet = mark.closest("article")?.getBoundingClientRect() ?? from;
  const x1 = from.right - origin.left;
  const y1 = from.bottom - origin.top + 1;
  const x2 = to.left - origin.left - 6;
  const y2 = to.top - origin.top + 32;
  const bend = sheet.right - origin.left + 20;
  return { d: `M${x1} ${y1}H${bend}V${y2}H${x2}`, x: x2, y: y2 };
}

/** The line from the open note to the evidence that triggered it. Decorative: the numbers and
 * highlights carry the same information. */
export function Leader({ active, traces }: { active: string | null; traces: readonly string[] }) {
  const svg = useRef<SVGSVGElement>(null);
  const [path, setPath] = useState<Line | null>(null);
  // When a new result opens, every other finding also shows its line for a moment.
  const [brief, setBrief] = useState<(Line & { n: number })[]>([]);

  useLayoutEffect(() => {
    const box = svg.current?.parentElement;
    if (!box) return;
    const measure = () => setPath(active ? lineOf(box, active) : null);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(box);
    return () => observer.disconnect();
  }, [active]);

  useLayoutEffect(() => {
    const box = svg.current?.parentElement;
    if (!box) return;
    setBrief(
      traces.flatMap((id, i) => {
        const line = lineOf(box, id);
        return line ? [{ ...line, n: i + 1 }] : [];
      }),
    );
  }, [traces]);

  return (
    <svg
      ref={svg}
      aria-hidden
      data-testid="leader"
      className="pointer-events-none absolute inset-0 h-full w-full overflow-visible">
      {brief.map((line) => (
        <path
          key={line.n}
          d={line.d}
          pathLength={1}
          strokeWidth={2}
          style={{ "--n": line.n } as CSSProperties}
          className="trace fill-none stroke-[#0a8fa3]"
        />
      ))}
      {path && (
        <>
          <path
            key={path.d}
            d={path.d}
            pathLength={1}
            strokeWidth={2}
            className="leader fill-none stroke-[#0a8fa3]"
          />
          <circle cx={path.x} cy={path.y} r={4} className="fill-lens" />
        </>
      )}
    </svg>
  );
}
