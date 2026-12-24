/** The outline and the fine lines of the glass shield, for the still picture and the moving one. */
export type Point = readonly [x: number, y: number];

interface Curve {
  /** Two points that pull the line, then its end. Without them the line is straight. */
  pull?: readonly [Point, Point];
  to: Point;
}

const TOP: Point = [0, 1.22];
const BOTTOM: Point = [0, -1.3];
export const START = TOP;
export const CURVES: readonly Curve[] = [
  { pull: [[0.34, 1.04], [0.68, 0.95]], to: [1, 0.93] },
  { to: [1, 0.12] },
  { pull: [[1, -0.58], [0.52, -1.02]], to: BOTTOM },
  { pull: [[-0.52, -1.02], [-1, -0.58]], to: [-1, 0.12] },
  { to: [-1, 0.93] },
  { pull: [[-0.68, 0.95], [-0.34, 1.04]], to: TOP },
];

/** The sizes of the outlines inside the glass, from the light to the edge. */
export const RINGS = [0.3, 0.5, 0.72] as const;

const TOWARD: readonly Point[] = [
  TOP, [1, 0.93], [1, 0.12], [0.66, -0.76], BOTTOM, [-0.66, -0.76], [-1, 0.12], [-1, 0.93],
];
/** Lines from the innermost ring to the edge. */
export const SPOKES: readonly (readonly [Point, Point])[] = TOWARD.map(([x, y]) => [
  [x * 0.3, y * 0.3],
  [x * 0.94, y * 0.94],
]);

/** For the still picture, where y points down. */
export function glassPath(size: number): string {
  const at = ([x, y]: Point) => `${(x * size).toFixed(3)} ${(-y * size).toFixed(3)}`;
  const steps = CURVES.map(({ pull, to }) => (pull ? `C${at(pull[0])} ${at(pull[1])} ${at(to)}` : `L${at(to)}`));
  return `M${at(START)}${steps.join("")}Z`;
}
