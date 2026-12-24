import { useEffect, useLayoutEffect, useRef, useState } from "react";

export const REFRESH_MS = 15_000;

/** The time, renewed often enough for "2 min ago" and for a new day at midnight. */
export function useNow(every: number): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), every);
    return () => clearInterval(timer);
  }, [every]);
  return now;
}

const calm = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Counts from the number shown last to the new one, and up from zero at first. */
export function useCount(target: number): number {
  const [shown, setShown] = useState(() => (calm() ? target : 0));
  const from = useRef(0);
  useEffect(() => {
    const start = from.current;
    const begin = performance.now();
    const length = calm() || start === target ? 0 : 700;
    let frame = requestAnimationFrame(function step(time) {
      const part = length ? Math.min(1, Math.max(0, (time - begin) / length)) : 1;
      const value = Math.round(start + (target - start) * (1 - (1 - part) ** 3));
      from.current = value;
      setShown(value);
      if (part < 1) frame = requestAnimationFrame(step);
    });
    return () => cancelAnimationFrame(frame);
  }, [target]);
  return shown;
}

/** Rows that move to another place in the list glide there instead of jumping. */
export function useGlide(ids: string) {
  const list = useRef<HTMLOListElement>(null);
  const tops = useRef(new Map<string, number>());
  useLayoutEffect(() => {
    const now = new Map<string, number>();
    for (const row of list.current?.querySelectorAll<HTMLElement>("[data-id]") ?? []) {
      const id = row.dataset.id ?? "";
      const before = tops.current.get(id);
      const top = row.offsetTop;
      now.set(id, top);
      if (before !== undefined && before !== top && !calm()) {
        row.animate([{ transform: `translateY(${before - top}px)` }, { transform: "none" }], {
          duration: 420,
          easing: "cubic-bezier(0.2, 0.8, 0.2, 1)",
        });
      }
    }
    tops.current = now;
  }, [ids]);
  return list;
}

/** The width of an element, before the first paint and after every change. */
export function useWidth<E extends HTMLElement>() {
  const box = useRef<E>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const element = box.current;
    if (!element) return;
    // A page that is hidden for a moment has no width. What it showed stays.
    const measure = () => setWidth((before) => element.clientWidth || before);
    measure();
    const watcher = new ResizeObserver(measure);
    watcher.observe(element);
    return () => watcher.disconnect();
  }, []);
  return [box, width] as const;
}
