import { useEffect, useRef, useState } from "react";
import { type Moving, isWeak, useReducedMotion, whenIdle } from "../../components/motion";
import still from "./scan-still.webp";

const load = () => import("./scan3d");

/** Fetches the 3D file while the page is idle, so that it is there when an examination begins. */
export function usePreparedScan() {
  const reduced = useReducedMotion();
  useEffect(() => {
    if (reduced || isWeak()) return;
    // Without the file, the still picture stays.
    return whenIdle(() => void load().catch(() => undefined));
  }, [reduced]);
}

/**
 * Shown only while the server examines something, and gone as soon as it is done. Decoration beside
 * text that says the same, so screen readers skip it. The still picture is there from the start.
 */
export function Scanning() {
  const host = useRef<HTMLDivElement>(null);
  const [moving, setMoving] = useState(false);
  const reduced = useReducedMotion();

  useEffect(() => {
    const box = host.current;
    if (!box || reduced || isWeak()) return;
    let scene: Moving | null = null;
    let stopped = false;
    const update = () => scene?.setRunning(!document.hidden);
    const stop = () => {
      stopped = true;
      scene?.dispose();
      scene = null;
      setMoving(false);
    };
    const start = async () => {
      try {
        const { mountScan } = await load();
        // The result may have come while the file was loading.
        if (stopped) return;
        scene = mountScan(box, () => setMoving(true), stop);
        update();
      } catch {
        // No WebGL, or the file did not load.
      }
    };
    void start();
    document.addEventListener("visibilitychange", update);
    return () => {
      document.removeEventListener("visibilitychange", update);
      stop();
    };
  }, [reduced]);

  return (
    <div ref={host} aria-hidden data-testid="scanning" data-moving={moving} className="relative min-h-0 flex-1 overflow-hidden">
      <img
        src={still}
        alt=""
        className={`absolute top-0 left-1/2 h-full max-w-none -translate-x-1/2 ${moving ? "invisible" : ""}`}
      />
    </div>
  );
}
