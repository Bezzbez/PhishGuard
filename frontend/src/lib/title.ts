import { useEffect } from "react";

/** Names the browser tab. Never a subject or a name from an email: others can see a tab. */
export function useTabName(name: string) {
  useEffect(() => {
    document.title = `${name} · PhishGuard`;
  }, [name]);
}
