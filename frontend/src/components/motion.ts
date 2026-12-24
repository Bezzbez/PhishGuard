import { useSyncExternalStore } from "react";

const still = window.matchMedia("(prefers-reduced-motion: reduce)");
const onStillChange = (changed: () => void) => {
  still.addEventListener("change", changed);
  return () => still.removeEventListener("change", changed);
};

/** True for people who asked their system for less movement. */
export const useReducedMotion = () => useSyncExternalStore(onStillChange, () => still.matches);

/** Two cores or little memory: better spent on the page itself. */
export function isWeak(): boolean {
  const { deviceMemory = 8, connection } = navigator as Navigator & {
    deviceMemory?: number;
    connection?: { saveData?: boolean };
  };
  return navigator.hardwareConcurrency <= 2 || deviceMemory < 4 || connection?.saveData === true;
}

/** Runs when the page has nothing better to do. Returns how to cancel it. */
export function whenIdle(work: () => void): () => void {
  // Safari has no requestIdleCallback.
  if (!("requestIdleCallback" in window)) {
    const timer = setTimeout(work, 300);
    return () => clearTimeout(timer);
  }
  const waiting = window.requestIdleCallback(work);
  return () => window.cancelIdleCallback(waiting);
}

/** What a 3D picture tells the page around it. */
export interface Moving {
  setRunning: (running: boolean) => void;
  dispose: () => void;
}

/** Slower than this on average, the still picture is better. */
const SLOW_FRAME_MS = 45;

/** Reports once when the first frames took too long. Call the result with the length of each frame. */
export function watchSpeed(onSlow: () => void): (ms: number) => void {
  let frames = 0;
  let total = 0;
  return (ms) => {
    frames += 1;
    // The first frames compile shaders and say nothing about the speed.
    if (frames > 10 && frames <= 50) total += ms;
    if (frames === 50 && total / 40 > SLOW_FRAME_MS) onSlow();
  };
}
