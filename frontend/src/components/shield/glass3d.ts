import {
  AdditiveBlending,
  BufferGeometry,
  Color,
  DoubleSide,
  ExtrudeGeometry,
  Group,
  LineLoop,
  LineSegments,
  type Material,
  Mesh,
  PerspectiveCamera,
  PlaneGeometry,
  Scene,
  ShaderMaterial,
  Shape,
  Vector3,
  WebGLRenderer,
} from "three";
import { type Moving, watchSpeed } from "../motion";
import { CURVES, RINGS, SPOKES, START } from "./glass";

const DEPTH = 0.3;
const BEVEL = 0.075;
/** How far it is turned at rest, so that people see how thick the glass is. */
const REST = -0.34;
/** Seconds until the shield rests. After that it is drawn only when the pointer moves. */
const SWING = 5;

const VERTEX = `
varying vec3 vNormalW; varying vec3 vView; varying vec2 vUv2; varying vec3 vLocal; varying vec3 vLocalNormal;
void main() {
  vec4 world = modelMatrix * vec4(position, 1.0);
  vLocal = position; vLocalNormal = normal; vUv2 = uv;
  vNormalW = mat3(modelMatrix) * normal;
  vView = cameraPosition - world.xyz;
  gl_Position = projectionMatrix * viewMatrix * world;
}`;

// One light in the middle of the glass. Everything is brighter the closer it is.
const LIT = `
uniform vec3 cyan; uniform float power;
varying vec3 vNormalW; varying vec3 vView; varying vec2 vUv2; varying vec3 vLocal; varying vec3 vLocalNormal;
float near(float fall) { return exp(-length(vLocal.xy) * fall) * power; }`;

const GLASS = `${LIT}
void main() {
  vec3 n = normalize(vNormalW), view = normalize(vView);
  if (!gl_FrontFacing) n = -n;
  float fresnel = pow(1.0 - abs(dot(n, view)), 3.0);
  vec3 key = normalize(vec3(-0.5, 0.9, 0.7));
  float shine = pow(max(dot(reflect(-key, n), view), 0.0), 38.0);
  // The flat front reflects a window. The rounded edge and the sides gather the light.
  float face = smoothstep(0.9, 0.99, abs(vLocalNormal.z)), side = 1.0 - face;
  float band = vLocal.x * 0.8 + vLocal.y;
  float window = (smoothstep(-0.2, 0.2, band) - smoothstep(0.55, 0.95, band)) * 0.6
    + (smoothstep(1.1, 1.16, band) - smoothstep(1.24, 1.3, band)) * 0.5;
  vec3 color = vec3(0.045, 0.13, 0.155) * (0.5 + 0.9 * max(dot(n, key), 0.0))
    + vec3(0.62, 0.8, 0.85) * (fresnel * 0.8 + shine * 0.55 + window * face * 0.12 + side * (0.12 + 0.4 * max(n.y, 0.0)))
    + cyan * (near(1.5) * 0.4 + side * (0.22 + near(0.7) * 0.7));
  gl_FragColor = vec4(color, clamp(0.4 + fresnel * 0.5 + shine * 0.4 + window * face * 0.07 + side * 0.3, 0.0, 1.0));
}`;

const LINE = `${LIT}
uniform float alpha;
void main() { gl_FragColor = vec4(mix(cyan, vec3(1.0), near(2.2) * 0.7), alpha * (0.35 + near(0.9))); }`;

const glow = (body: string) => `${LIT}
void main() { float r = length(vUv2 * 2.0 - 1.0); ${body} }`;

function outline(size: number): Shape {
  const shape = new Shape();
  shape.moveTo(START[0] * size, START[1] * size);
  for (const { pull, to } of CURVES) {
    const x = to[0] * size;
    const y = to[1] * size;
    if (pull) {
      const [[ax, ay], [bx, by]] = pull;
      shape.bezierCurveTo(ax * size, ay * size, bx * size, by * size, x, y);
    } else shape.lineTo(x, y);
  }
  return shape;
}

/**
 * Draws a shield of thick glass with one light in the middle. Decoration: it shows no state.
 * Throws when the browser has no usable WebGL.
 */
export function mountGlass(host: HTMLElement, onReady: () => void, onSlow: () => void): Moving {
  const renderer = new WebGLRenderer({
    alpha: true,
    antialias: true,
    failIfMajorPerformanceCaveat: true,
    powerPreference: "low-power",
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.domElement.className = "absolute inset-0";
  host.append(renderer.domElement);

  const scene = new Scene();
  const camera = new PerspectiveCamera(28, 1, 0.1, 40);
  camera.position.set(0, 0, 6.4);

  const light = { cyan: { value: new Color("#63d2e3") }, power: { value: 0 } };
  const materials: Material[] = [];
  const shapes: BufferGeometry[] = [];
  const material = (fragmentShader: string, uniforms: Record<string, { value: unknown }> = {}) => {
    const made = new ShaderMaterial({
      uniforms: { ...light, ...uniforms },
      vertexShader: VERTEX,
      fragmentShader,
      side: DoubleSide,
      transparent: true,
      depthWrite: false,
    });
    materials.push(made);
    return made;
  };
  const keep = <G extends BufferGeometry>(shape: G) => {
    shapes.push(shape);
    return shape;
  };

  const shield = new Group();
  scene.add(shield);
  const body = new Mesh(
    keep(new ExtrudeGeometry(outline(0.94), {
      depth: DEPTH, bevelEnabled: true, bevelSize: BEVEL, bevelThickness: BEVEL, bevelSegments: 5, curveSegments: 28,
    })),
    material(GLASS),
  );
  body.position.z = -DEPTH / 2;
  body.renderOrder = 2;
  shield.add(body);

  const loop = (size: number, z: number, alpha: number) => {
    const points = outline(size).getPoints(28).map((p) => new Vector3(p.x, p.y, z));
    const line = new LineLoop(keep(new BufferGeometry().setFromPoints(points)), material(LINE, { alpha: { value: alpha } }));
    line.renderOrder = 3;
    shield.add(line);
  };
  const front = DEPTH / 2 + BEVEL + 0.002;
  loop(0.94, front, 0.75);
  loop(0.94, -front, 0.35);
  // Each ring lies a little deeper, so they move apart when the shield turns.
  RINGS.forEach((size, i) => loop(size, 0.04 - i * 0.05, 0.6));
  const ends = SPOKES.flatMap((pair) => pair.map(([x, y]) => new Vector3(x, y, 0)));
  const spokes = new LineSegments(keep(new BufferGeometry().setFromPoints(ends)), material(LINE, { alpha: { value: 0.32 } }));
  spokes.renderOrder = 3;
  shield.add(spokes);

  const shine = (size: number, order: number, z: number, fragment: string) => {
    const lit = material(glow(fragment));
    lit.blending = AdditiveBlending;
    lit.depthTest = false;
    const plane = new Mesh(keep(new PlaneGeometry(size, size)), lit);
    plane.renderOrder = order;
    plane.position.z = z;
    scene.add(plane);
  };
  shine(3.8, 0, -0.6, "gl_FragColor = vec4(cyan, pow(max(1.0 - r, 0.0), 2.0) * 0.3 * power);");
  shine(1.5, 5, 0, `float a = smoothstep(0.075, 0.03, r) + pow(max(1.0 - r, 0.0), 3.0) * 0.55;
    gl_FragColor = vec4(mix(cyan, vec3(1.0), smoothstep(0.16, 0.02, r)), a * power);`);

  let frame = 0;
  let elapsed = 0;
  let before: number | null = null;
  let turn = 0;
  let tilt = 0;
  let running = false;
  let ready = false;
  const speed = watchSpeed(onSlow);
  const wake = () => {
    if (running && frame === 0) frame = requestAnimationFrame(draw);
  };

  const resize = () => {
    const { clientWidth: width, clientHeight: height } = host;
    if (width === 0 || height === 0) return;
    renderer.setSize(width, height);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    // A new size clears the picture.
    wake();
  };
  const sizes = new ResizeObserver(resize);
  sizes.observe(host);
  resize();

  let across = 0;
  let down = 0;
  const follow = (event: PointerEvent) => {
    across = (event.clientX / window.innerWidth - 0.5) * 0.55;
    down = (event.clientY / window.innerHeight - 0.5) * 0.22;
    wake();
  };
  window.addEventListener("pointermove", follow, { passive: true });

  const draw = (now: number) => {
    frame = 0;
    const ms = before === null ? 0 : now - before;
    before = now;
    // After a pause, go on where it stopped.
    elapsed += Math.min(ms, 100) / 1000;
    turn += (across - turn) * 0.05;
    tilt += (down - tilt) * 0.05;
    // It begins like the still picture: from the front, and already lit.
    const begun = 1 - Math.max(0, 1 - elapsed / 1.8) ** 3;
    const swing = Math.max(0, 1 - elapsed / SWING) ** 2;
    light.power.value = 0.8 + 0.2 * begun;
    shield.rotation.y = REST * begun + Math.sin(elapsed * 1.5) * 0.42 * swing + turn;
    shield.rotation.x = 0.05 * begun + tilt;
    renderer.render(scene, camera);
    const settled = Math.abs(across - turn) < 0.002 && Math.abs(down - tilt) < 0.002;
    if (elapsed < SWING || !settled) frame = requestAnimationFrame(draw);
    else before = null;
    if (!ready) onReady();
    ready = true;
    // Last, because a slow computer removes the whole picture here.
    speed(ms);
  };

  return {
    setRunning: (next) => {
      cancelAnimationFrame(frame);
      frame = 0;
      before = null;
      running = next;
      wake();
    },
    dispose: () => {
      running = false;
      cancelAnimationFrame(frame);
      sizes.disconnect();
      window.removeEventListener("pointermove", follow);
      for (const shape of shapes) shape.dispose();
      for (const made of materials) made.dispose();
      renderer.dispose();
      renderer.forceContextLoss();
      renderer.domElement.remove();
    },
  };
}
