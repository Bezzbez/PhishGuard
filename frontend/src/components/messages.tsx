import { X } from "lucide-react";
import { type ReactNode, createContext, useCallback, useContext, useEffect, useState } from "react";

const SHOWN_MS = 8000;
const Say = createContext<(text: string) => void>(() => undefined);

/** Confirms an action whose result cannot be seen on the page. Problems stay next to their cause. */
export const useSay = () => useContext(Say);

export function Messages({ children }: { children: ReactNode }) {
  const [message, setMessage] = useState<{ text: string; at: number } | null>(null);
  const [held, setHeld] = useState(false);
  const say = useCallback((text: string) => setMessage({ text, at: Date.now() }), []);
  useEffect(() => {
    if (!message || held) return;
    const timer = setTimeout(() => setMessage(null), SHOWN_MS);
    return () => clearTimeout(timer);
  }, [message, held]);
  return (
    <Say value={say}>
      {children}
      <div role="status" aria-label="Messages" className="fixed inset-x-4 bottom-4 z-20 flex justify-center sm:justify-end">
        {message && (
          <div
            key={message.at}
            onPointerEnter={() => setHeld(true)}
            onPointerLeave={() => setHeld(false)}
            onFocus={() => setHeld(true)}
            onBlur={() => setHeld(false)}
            className="arrive flex max-w-md items-center gap-2 border border-ink bg-raised pr-1 pl-4 text-sm"
          >
            <p className="py-3">
              <span aria-hidden className="mr-2 font-bold">✓</span>
              {message.text}
            </p>
            <button
              type="button"
              aria-label="Close the message"
              onClick={() => {
                setMessage(null);
                setHeld(false);
              }}
              className="grid size-11 shrink-0 place-items-center text-muted hover:text-ink"
            >
              <X size={16} aria-hidden />
            </button>
          </div>
        )}
      </div>
    </Say>
  );
}
