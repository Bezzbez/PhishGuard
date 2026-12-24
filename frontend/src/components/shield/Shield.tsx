import { useCallback, useRef } from "react";
import { COLORS, FACETS, type Lights, brightness, shade } from "./facets";
import { type Mount, useMovingPicture } from "./useMovingPicture";

/**
 * Decoration beside text that says the same, so screen readers skip it. A still picture is there
 * from the start. The moving one replaces it when the page is idle and the computer can do it.
 */
export function Shield({ lights, className }: { lights: Lights; className: string }) {
  const host = useRef<HTMLDivElement>(null);
  const load = useCallback(async (): Promise<Mount> => {
    const { mountShield } = await import("./shield3d");
    return (box, onReady, onSlow) => mountShield(box, lights, onReady, onSlow);
  }, [lights]);
  const moving = useMovingPicture(host, load);

  return (
    <div ref={host} aria-hidden data-testid="shield" data-moving={moving} className={`relative ${className}`}>
      <svg viewBox="-1.32 -1.4 2.64 2.8" className={`size-full ${moving ? "invisible" : ""}`}>
        {FACETS.map((facet, i) => (
          <polygon
            key={i}
            points={facet.corners.map(([x, y]) => `${x},${-y}`).join(" ")}
            fill={shade(COLORS[lights[facet.side]], brightness(facet))}
            stroke="#0c0e10"
            strokeWidth="0.012"
            strokeLinejoin="round"
          />
        ))}
      </svg>
    </div>
  );
}
