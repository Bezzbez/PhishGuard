import {
  AdditiveBlending,
  BufferGeometry,
  Color,
  DoubleSide,
  ExtrudeGeometry,
  Group,
  Line,
  LineLoop,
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
import { type Moving, watchSpeed } from "../../components/motion";

/** Where the light stands in the still picture, and where the moving one begins. */
const START = 0.62;
const LOWEST = -0.95;
const HIGHEST = 1.6;
/** Seconds for the way down and up again. */
const ROUND = 4.6;
const TURN = -0.4;

type Point = readonly [number, number];

const VERTEX = `
varying vec3 vWorld; varying vec3 vNormalW; varying vec3 vView; varying vec2 vUv2; varying vec3 vLocal; varying vec3 vLocalNormal;
void main() {
  vec4 world = modelMatrix * vec4(position, 1.0);
  vWorld = world.xyz; vLocal = position; vLocalNormal = normal; vUv2 = uv;
  vNormalW = normalize(mat3(modelMatrix) * normal);
  vView = normalize(cameraPosition - world.xyz);
  gl_Position = projectionMatrix * viewMatrix * world;
}`;

// The light is a flat sheet at one height. Every surface that it cuts shows a bright line with some spill.
const BEAM = `
uniform float scan; uniform vec3 cyan;
varying vec3 vWorld; varying vec3 vNormalW; varying vec3 vView; varying vec2 vUv2; varying vec3 vLocal; varying vec3 vLocalNormal;
float core() { return smoothstep(0.016, 0.004, abs(vWorld.y - scan)); }
float spill() { return exp(-abs(vWorld.y - scan) * 3.4); }
float near() { return exp(-abs(vWorld.y - scan) * 13.0); }`;

const GLASS = `${BEAM}
uniform vec3 body; uniform float alpha; uniform float rim;
void main() {
  vec3 n = normalize(vNormalW); if (!gl_FrontFacing) n = -n;
  float fresnel = pow(1.0 - abs(dot(n, vView)), 3.0);
  vec3 key = normalize(vec3(-0.5, 0.9, 0.7));
  float shine = pow(max(dot(reflect(-key, n), vView), 0.0), 38.0);
  float lit = max(dot(n, key), 0.0);
  float c = core(), p = spill(), q = near();
  // A soft window reflected in the flat glass, and light that gathers in its rounded edges.
  float face = smoothstep(0.9, 0.99, abs(vLocalNormal.z)), side = 1.0 - face;
  float band = vLocal.x * 0.8 + vLocal.y;
  float window = (smoothstep(-0.95, -0.55, band) - smoothstep(-0.3, 0.02, band)) * 0.7
    + (smoothstep(0.12, 0.2, band) - smoothstep(0.3, 0.36, band)) * 0.45;
  vec3 color = body * (0.45 + 0.9 * lit)
    + vec3(0.62, 0.78, 0.83) * (fresnel * rim + shine * 0.5 + window * face * rim * 0.13 + side * (0.16 + 0.5 * max(n.y, 0.0)) * rim)
    + cyan * (p * 0.22 + q * 0.5 + side * p * 0.75) + mix(cyan, vec3(1.0), 0.55) * c * 1.3;
  gl_FragColor = vec4(color, clamp(alpha + fresnel * 0.5 + shine * 0.4 + window * face * 0.06 + side * 0.35 + p * 0.08 + q * 0.22 + c, 0.0, 1.0));
}`;

const PAPER = `${BEAM}
void main() {
  vec3 color = vec3(0.91, 0.925, 0.925) * (0.2 + 0.46 * spill()) + cyan * near() * 0.42 + mix(cyan, vec3(1.0), 0.7) * core();
  gl_FragColor = vec4(color, 1.0);
}`;

const INK = `${BEAM}
void main() { gl_FragColor = vec4(vec3(0.05, 0.07, 0.08) + cyan * core(), 0.42 + 0.5 * spill()); }`;

const EDGE = `${BEAM}
uniform float alpha;
void main() {
  float p = spill(), q = near();
  gl_FragColor = vec4(mix(vec3(0.55, 0.66, 0.7), cyan, clamp(p * 1.4, 0.0, 1.0)) + q * 0.5, alpha + p * 0.5 + q * 0.4);
}`;

const glow = (body: string) => `${BEAM}
void main() { vec2 p = vUv2 * 2.0 - 1.0; ${body} }`;

/** A polygon with rounded corners. */
function rounded(points: readonly Point[], radius: number): Shape {
  const shape = new Shape();
  const toward = ([x, y]: Point, [tx, ty]: Point): Point => {
    const length = Math.hypot(tx - x, ty - y);
    return [x + ((tx - x) / length) * radius, y + ((ty - y) / length) * radius];
  };
  points.forEach((corner, i) => {
    const before = points[(i + points.length - 1) % points.length] ?? corner;
    const after = points[(i + 1) % points.length] ?? corner;
    const [ax, ay] = toward(corner, before);
    const [bx, by] = toward(corner, after);
    if (i === 0) shape.moveTo(ax, ay);
    else shape.lineTo(ax, ay);
    shape.quadraticCurveTo(corner[0], corner[1], bx, by);
  });
  shape.closePath();
  return shape;
}

/**
 * Draws a glass envelope and one line of light that goes up and down. It says that work is going on,
 * not how far it is. The lines on the letter are shapes, never the text of the email.
 * Throws when the browser has no usable WebGL.
 */
export function mountScan(host: HTMLElement, onReady: () => void, onSlow: () => void): Moving {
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
  camera.position.set(0, 1.5, 8.6);
  camera.lookAt(0, 0.42, 0);

  const light = { scan: { value: START }, cyan: { value: new Color("#63d2e3") } };
  const materials: Material[] = [];
  const shapes: BufferGeometry[] = [];
  const material = (fragmentShader: string, uniforms: Record<string, { value: unknown }> = {}, solid = false) => {
    const made = new ShaderMaterial({
      uniforms: { ...light, ...uniforms },
      vertexShader: VERTEX,
      fragmentShader,
      side: DoubleSide,
      transparent: !solid,
      depthWrite: solid,
    });
    materials.push(made);
    return made;
  };
  const keep = <G extends BufferGeometry>(shape: G) => {
    shapes.push(shape);
    return shape;
  };
  const edge = (alpha: number) => material(EDGE, { alpha: { value: alpha } });

  const envelope = new Group();
  envelope.rotation.set(0.1, TURN, 0);
  scene.add(envelope);

  const slab = (
    outline: readonly Point[],
    { radius, depth, z, order, color, alpha, rim, line }: {
      radius: number; depth: number; z: number; order: number;
      color: string; alpha: number; rim: number; line: number;
    },
  ) => {
    const shape = rounded(outline, radius);
    const body = new Mesh(
      keep(new ExtrudeGeometry(shape, {
        depth, bevelEnabled: true, bevelSize: 0.03, bevelThickness: 0.03, bevelSegments: 4, curveSegments: 10,
      })),
      material(GLASS, { body: { value: new Color(color) }, alpha: { value: alpha }, rim: { value: rim } }),
    );
    body.position.z = z;
    body.renderOrder = order;
    const border = shape.getPoints(10).map((p) => new Vector3(p.x, p.y, depth + 0.031));
    const outlined = new LineLoop(keep(new BufferGeometry().setFromPoints(border)), edge(line));
    outlined.renderOrder = order + 1;
    body.add(outlined);
    envelope.add(body);
    return body;
  };

  const [w, h] = [1.6, 1];
  slab([[-w, -h], [w, -h], [w, h], [-w, h]], {
    radius: 0.1, depth: 0.09, z: -0.26, order: 1, color: "#12262d", alpha: 0.6, rim: 0.7, line: 0.2,
  });
  const flap = slab([[0.03 - w, 0.05], [w - 0.03, 0.05], [0, 1.25]], {
    radius: 0.12, depth: 0.05, z: -0.24, order: 1, color: "#17323a", alpha: 0.55, rim: 0.8, line: 0.25,
  });
  flap.position.y = h;
  flap.rotation.x = -0.35;

  const letter = new Mesh(
    keep(new ExtrudeGeometry(rounded([[-1.32, -0.86], [1.32, -0.86], [1.32, 1.72], [-1.32, 1.72]], 0.04), {
      depth: 0.015, bevelEnabled: false,
    })),
    material(PAPER, {}, true),
  );
  letter.position.z = -0.07;
  letter.renderOrder = 3;
  envelope.add(letter);
  const ink = material(INK);
  const stroke = (y: number, width: number, height: number) => {
    const line = new Mesh(keep(new PlaneGeometry(width, height)), ink);
    line.position.set(width / 2 - 1.12, y, -0.05);
    line.renderOrder = 4;
    envelope.add(line);
  };
  stroke(1.5, 0.62, 0.05);
  stroke(1.37, 0.95, 0.05);
  stroke(1.12, 1.45, 0.095);
  [2.1, 1.95, 2.2, 1.2, 0, 2.05, 2.2, 1.7, 0, 0.9, 0.7].forEach((width, i) => {
    if (width > 0) stroke(0.88 - i * 0.145, width, 0.042);
  });

  slab([[-w, -h], [w, -h], [w, h], [0, -0.18], [-w, h]], {
    radius: 0.1, depth: 0.09, z: 0.05, order: 6, color: "#173038", alpha: 0.4, rim: 1, line: 0.3,
  });
  const fold = edge(0.26);
  for (const side of [-1, 1]) {
    const ends = [new Vector3(side * (w - 0.05), 0.05 - h, 0.175), new Vector3(side * 0.2, -0.27, 0.175)];
    const line = new Line(keep(new BufferGeometry().setFromPoints(ends)), fold);
    line.renderOrder = 8;
    envelope.add(line);
  }

  const shineOf = (width: number, height: number, order: number, fragment: string) => {
    const lit = material(glow(fragment));
    lit.blending = AdditiveBlending;
    lit.depthTest = false;
    const plane = new Mesh(keep(new PlaneGeometry(width, height)), lit);
    plane.renderOrder = order;
    scene.add(plane);
    return plane;
  };
  const halo = shineOf(8, 5, 0, "gl_FragColor = vec4(cyan, pow(max(1.0 - length(p * vec2(1.0, 1.15)), 0.0), 2.4) * 0.17);");
  halo.position.z = -1.6;
  const sheet = shineOf(5.4, 2.6, 10, "gl_FragColor = vec4(cyan, pow(1.0 - abs(p.x), 1.3) * pow(1.0 - abs(p.y), 1.2) * 0.34);");
  sheet.rotation.x = -Math.PI / 2;
  const line = shineOf(5.6, 0.5, 11, `float y = abs(p.y);
    float a = pow(1.0 - abs(p.x), 0.8) * (smoothstep(0.035, 0.0, y) * 0.95 + exp(-y * 9.0) * 0.4);
    gl_FragColor = vec4(mix(cyan, vec3(1.0), smoothstep(0.05, 0.0, y) * 0.6), a);`);
  line.position.z = 0.35;
  line.quaternion.copy(camera.quaternion);

  const resize = () => {
    const { clientWidth: width, clientHeight: height } = host;
    if (width === 0 || height === 0) return;
    renderer.setSize(width, height);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  };
  const sizes = new ResizeObserver(resize);
  sizes.observe(host);
  resize();

  const middle = (HIGHEST + LOWEST) / 2;
  const reach = (HIGHEST - LOWEST) / 2;
  // Begins where the still picture shows it, on the way down.
  const phase = Math.PI - Math.asin((START - middle) / reach);
  const speed = watchSpeed(onSlow);
  let frame = 0;
  let elapsed = 0;
  let before: number | null = null;
  let ready = false;
  const draw = (now: number) => {
    frame = requestAnimationFrame(draw);
    const ms = before === null ? 0 : now - before;
    before = now;
    // After a pause, go on where it stopped.
    elapsed += Math.min(ms, 100) / 1000;
    const height = middle + reach * Math.sin(phase + (elapsed * 2 * Math.PI) / ROUND);
    light.scan.value = height;
    for (const shine of [halo, sheet, line]) shine.position.y = height;
    envelope.rotation.y = TURN + Math.sin(elapsed * 0.7) * 0.14;
    renderer.render(scene, camera);
    if (!ready) onReady();
    ready = true;
    speed(ms);
  };

  return {
    setRunning: (running) => {
      cancelAnimationFrame(frame);
      before = null;
      if (running) frame = requestAnimationFrame(draw);
    },
    dispose: () => {
      cancelAnimationFrame(frame);
      sizes.disconnect();
      for (const shape of shapes) shape.dispose();
      for (const made of materials) made.dispose();
      renderer.dispose();
      renderer.forceContextLoss();
      renderer.domElement.remove();
    },
  };
}
