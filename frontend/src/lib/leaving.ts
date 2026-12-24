import { useCallback, useEffect, useRef } from "react";

/**
 * Gives a signal that ends when the person leaves the page, or when the page shows something else.
 * Work that finishes later must not pull them back.
 */
export function useWhileHere(what = ""): () => AbortSignal {
  const visit = useRef<AbortController | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    visit.current = controller;
    return () => controller.abort();
  }, [what]);
  return useCallback(() => visit.current?.signal ?? AbortSignal.abort(), []);
}

/** What to tell the person. Leaving is not a problem. */
export const problemText = (error: Error | null): string | null =>
  !error || error.name === "AbortError" ? null : error.message;
