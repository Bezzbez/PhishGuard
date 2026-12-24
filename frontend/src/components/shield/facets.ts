import type { AnalysisResult, Severity } from "../../lib/api";

/** One side of the shield for each kind of check, clockwise from the top right. */
export const SIDES = ["authentication", "urls", "content", "attachments", "sender"] as const;
export type Side = (typeof SIDES)[number];
/** Dark was not checked, dim was partly checked, plain was checked, and a color has a finding. */
export type Light = "dark" | "dim" | "plain" | "medium" | "high";
export type Lights = Record<Side, Light>;

export const COLORS: Record<Light, string> = {
  dark: "#1a1f24",
  dim: "#5b676e",
  plain: "#c3cdd0",
  medium: "#f2dc7a",
  high: "#ff6b6e",
};

const BY_STATE = { checked: "plain", partial: "dim", not_checked: "dark" } as const;

/** Without a result, as on the sign-in page. */
export const UNLIT: Lights = {
  authentication: "plain",
  urls: "plain",
  content: "plain",
  attachments: "plain",
  sender: "plain",
};

export function lightsOf(result: Pick<AnalysisResult, "checks" | "findings">): Lights {
  const lights = { ...UNLIT };
  for (const side of SIDES) {
    const found = result.findings.filter((f) => f.category === side).map((f) => f.severity);
    const state = result.checks.find((c) => c.category === side)?.state ?? "not_checked";
    lights[side] = strongestLight(found) ?? BY_STATE[state];
  }
  return lights;
}

function strongestLight(found: readonly Severity[]): Light | undefined {
  // Weak signs are normal in harmless email, so they do not color a side.
  return found.includes("high") ? "high" : found.includes("medium") ? "medium" : undefined;
}

type Point = readonly [x: number, y: number, z: number];
export interface Facet {
  side: Side;
  corners: readonly Point[];
}

// Ten corners, clockwise from the top. Two edges belong to each side.
const EDGE: readonly (readonly [number, number])[] = [
  [0, 1.2], [0.52, 1.02], [1, 0.95], [1, 0.12], [0.7, -0.58],
  [0, -1.2], [-0.7, -0.58], [-1, 0.12], [-1, 0.95], [-0.52, 1.02],
];
const BOSS: Point = [0, 0.12, 0.62];
const RING = { size: 0.56, z: 0.44 };

const outer = (i: number): Point => {
  const [x, y] = EDGE[i % 10] ?? [0, 0];
  return [x, y, 0];
};
const inner = (i: number): Point => {
  const [x, y] = EDGE[i % 10] ?? [0, 0];
  return [x * RING.size, BOSS[1] + (y - BOSS[1]) * RING.size, RING.z];
};

/** Every flat piece of the front: triangles around the middle and a ring of four-sided ones. */
export const FACETS: readonly Facet[] = SIDES.flatMap((side, s) =>
  [2 * s, 2 * s + 1].flatMap((i) => [
    { side, corners: [BOSS, inner(i + 1), inner(i)] },
    { side, corners: [inner(i), inner(i + 1), outer(i + 1), outer(i)] },
  ]),
);
export const OUTLINE = EDGE;

const LIGHT = unit([-0.45, 0.6, 0.85]);

/** How much light falls on a flat piece, from 0 to 1. For the still picture. */
export function brightness({ corners }: Facet): number {
  const [a, b, c] = corners;
  if (!a || !b || !c) return 0;
  const u = [b[0] - a[0], b[1] - a[1], b[2] - a[2]] as const;
  const v = [c[0] - a[0], c[1] - a[1], c[2] - a[2]] as const;
  const [x, y, z] = unit([u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]);
  // The corners may run either way. The front always faces the reader.
  const turn = z < 0 ? -1 : 1;
  return Math.max(0, turn * (x * LIGHT[0] + y * LIGHT[1] + z * LIGHT[2]));
}

function unit([x, y, z]: Point): Point {
  const length = Math.hypot(x, y, z) || 1;
  return [x / length, y / length, z / length];
}

export function shade(color: string, light: number): string {
  const strength = 0.35 + 0.65 * light;
  const part = (from: number) => Math.round(parseInt(color.slice(from, from + 2), 16) * strength);
  return `rgb(${part(1)} ${part(3)} ${part(5)})`;
}
