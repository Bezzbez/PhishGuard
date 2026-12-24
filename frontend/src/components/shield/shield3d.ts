import {
  AmbientLight,
  BufferGeometry,
  Color,
  DirectionalLight,
  DoubleSide,
  Float32BufferAttribute,
  Group,
  LineBasicMaterial,
  LineSegments,
  Mesh,
  MeshStandardMaterial,
  PerspectiveCamera,
  Scene,
  WebGLRenderer,
} from "three";
import { type Moving, watchSpeed } from "../motion";
import { COLORS, FACETS, type Lights, OUTLINE, SIDES } from "./facets";

const THICK = -0.16;
/** Seconds until the shield rests. After that it is drawn only when the pointer moves. */
const SWING = 5;

function geometry(positions: number[]): BufferGeometry {
  const shape = new BufferGeometry();
  shape.setAttribute("position", new Float32BufferAttribute(positions, 3));
  shape.computeVertexNormals();
  return shape;
}

/**
 * Draws the moving shield into the host. Throws when the browser has no usable WebGL.
 * `onReady` follows the first picture, `onSlow` when this computer cannot keep up.
 */
export function mountShield(host: HTMLElement, lights: Lights, onReady: () => void, onSlow: () => void): Moving {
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
  const camera = new PerspectiveCamera(28, 1, 0.1, 20);
  camera.position.set(0, 0, 5.6);
  const key = new DirectionalLight("#ffffff", 3.2);
  key.position.set(-2.2, 3, 4);
  const rim = new DirectionalLight("#63d2e3", 1.1);
  rim.position.set(3, -1, 1.5);
  scene.add(key, rim, new AmbientLight("#ffffff", 0.55));

  const shield = new Group();
  scene.add(shield);
  const dark = new Color(COLORS.dark);
  const sides = SIDES.map((side) => {
    const material = new MeshStandardMaterial({
      color: dark, flatShading: true, metalness: 0.25, roughness: 0.42, side: DoubleSide,
    });
    const positions = FACETS.filter((f) => f.side === side).flatMap(({ corners }) => {
      const [a, b, c, d] = corners;
      if (!a || !b || !c) return [];
      return d ? [...a, ...b, ...c, ...a, ...c, ...d] : [...a, ...b, ...c];
    });
    shield.add(new Mesh(geometry(positions), material));
    return { material, target: new Color(COLORS[lights[side]]) };
  });

  const body: number[] = [];
  const seams: number[] = [];
  OUTLINE.forEach(([x, y], i) => {
    const [nx, ny] = OUTLINE[(i + 1) % OUTLINE.length] ?? [0, 0];
    body.push(x, y, 0, nx, ny, 0, nx, ny, THICK, x, y, 0, nx, ny, THICK, x, y, THICK);
    body.push(0, 0.12, THICK, x, y, THICK, nx, ny, THICK);
  });
  for (const { corners } of FACETS) {
    corners.forEach((corner, i) => {
      const next = corners[(i + 1) % corners.length];
      if (next) seams.push(corner[0], corner[1], corner[2] + 0.004, next[0], next[1], next[2] + 0.004);
    });
  }
  const steel = new MeshStandardMaterial({
    color: "#39434a", flatShading: true, metalness: 0.4, roughness: 0.5, side: DoubleSide,
  });
  const line = new LineBasicMaterial({ color: "#0c0e10" });
  shield.add(new Mesh(geometry(body), steel), new LineSegments(geometry(seams), line));

  let frame = 0;
  let elapsed = 0;
  let before: number | null = null;
  let turn = 0;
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

  let pull = 0;
  const follow = (event: PointerEvent) => {
    pull = event.clientX / window.innerWidth - 0.5;
    wake();
  };
  window.addEventListener("pointermove", follow, { passive: true });

  const draw = (now: number) => {
    frame = 0;
    const ms = before === null ? 0 : now - before;
    before = now;
    // After a pause, go on where it stopped.
    elapsed += Math.min(ms, 100) / 1000;
    turn += (pull * 0.6 - turn) * 0.05;
    const swing = Math.max(0, 1 - elapsed / SWING) ** 2;
    shield.rotation.y = Math.sin(elapsed * 1.6) * 0.5 * swing + turn;
    shield.rotation.x = Math.sin(elapsed * 1.1) * 0.07 * swing;
    // The sides light up one after another.
    sides.forEach(({ material, target }, i) => {
      const share = Math.max(0, Math.min(1, (elapsed - i * 0.14) / 0.5));
      material.color.lerpColors(dark, target, share);
    });
    renderer.render(scene, camera);
    if (elapsed < SWING || Math.abs(pull * 0.6 - turn) > 0.002) frame = requestAnimationFrame(draw);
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
      shield.traverse((part) => {
        if (part instanceof Mesh || part instanceof LineSegments) (part.geometry as BufferGeometry).dispose();
      });
      for (const material of [steel, line, ...sides.map((s) => s.material)]) material.dispose();
      renderer.dispose();
      renderer.forceContextLoss();
      renderer.domElement.remove();
    },
  };
}
