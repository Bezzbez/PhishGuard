import { type RefObject, useEffect, useState } from "react";
import { type Moving, isWeak, useReducedMotion, whenIdle } from "../motion";

export type Mount = (box: HTMLElement, onReady: () => void, onSlow: () => void) => Moving;

/**
 * Loads a 3D picture into the box when it is in view, the page is idle and the computer can do it.
 * Returns whether it is drawn, so that the still picture stays until then. `load` must be stable.
 */
export function useMovingPicture(host: RefObject<HTMLElement | null>, load: () => Promise<Mount>): boolean {
  const [moving, setMoving] = useState(false);
  const reduced = useReducedMotion();

  useEffect(() => {
    const box = host.current;
    if (!box || reduced || isWeak()) return;
    let picture: Moving | null = null;
    let stopped = false;
    let asked = false;
    let inView = false;
    const update = () => picture?.setRunning(inView && !document.hidden);
    const stop = () => {
      stopped = true;
      picture?.dispose();
      picture = null;
      setMoving(false);
    };
    const start = async () => {
      try {
        const mount = await load();
        // The page may have changed while the file was loading.
        if (stopped) return;
        picture = mount(box, () => setMoving(true), stop);
        update();
      } catch {
        // No WebGL, or the file did not load. The still picture stays.
      }
    };
    const watcher = new IntersectionObserver((entries) => {
      inView = entries.some((e) => e.isIntersecting);
      if (inView && !asked) {
        asked = true;
        whenIdle(() => void start());
      }
      update();
    });
    watcher.observe(box);
    document.addEventListener("visibilitychange", update);
    return () => {
      watcher.disconnect();
      document.removeEventListener("visibilitychange", update);
      stop();
    };
  }, [host, load, reduced]);

  return moving;
}
