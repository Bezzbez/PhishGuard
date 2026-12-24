import { useId, useRef } from "react";
import { RINGS, SPOKES, glassPath } from "./glass";
import { type Mount, useMovingPicture } from "./useMovingPicture";

const load = async (): Promise<Mount> => (await import("./glass3d")).mountGlass;

/** Decoration on the signed-out pages. It shows no state, so screen readers skip it. */
export function GlassShield({ className }: { className: string }) {
  const host = useRef<HTMLDivElement>(null);
  const moving = useMovingPicture(host, load);
  const id = useId();
  return (
    <div ref={host} aria-hidden data-testid="glass" data-moving={moving} className={`relative ${className}`}>
      <svg viewBox="-1.6 -1.6 3.2 3.2" className={`size-full ${moving ? "invisible" : ""}`}>
        <defs>
          <radialGradient id={`${id}halo`}>
            <stop offset="0" stopColor="#63d2e3" stopOpacity="0.2" />
            <stop offset="1" stopColor="#63d2e3" stopOpacity="0" />
          </radialGradient>
          <radialGradient id={`${id}body`} gradientUnits="userSpaceOnUse" cx="0" cy="0" r="1.4">
            <stop offset="0" stopColor="#2c7480" />
            <stop offset="0.45" stopColor="#153a43" />
            <stop offset="1" stopColor="#0f242a" />
          </radialGradient>
          <radialGradient id={`${id}core`}>
            <stop offset="0" stopColor="#ffffff" />
            <stop offset="0.12" stopColor="#d8f6fb" />
            <stop offset="0.3" stopColor="#63d2e3" stopOpacity="0.35" />
            <stop offset="1" stopColor="#63d2e3" stopOpacity="0" />
          </radialGradient>
        </defs>
        <circle r="1.6" fill={`url(#${id}halo)`} />
        <path d={glassPath(1)} fill={`url(#${id}body)`} stroke="#8fdbe7" strokeOpacity="0.75" strokeWidth="0.014" />
        <g fill="none" stroke="#63d2e3" strokeWidth="0.008">
          <path d={glassPath(0.94)} strokeOpacity="0.55" />
          {RINGS.map((size) => (
            <path key={size} d={glassPath(size)} strokeOpacity={0.8 - size * 0.6} />
          ))}
          {SPOKES.map(([[ax, ay], [bx, by]]) => (
            <line key={`${bx} ${by}`} x1={ax} y1={-ay} x2={bx} y2={-by} strokeOpacity="0.25" />
          ))}
        </g>
        <circle r="0.5" fill={`url(#${id}core)`} />
      </svg>
    </div>
  );
}
