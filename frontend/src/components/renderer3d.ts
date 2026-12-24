import { WebGLRenderer } from "three";

/**
 * A renderer for a small 3D picture, already in the host. Throws when the browser has no usable WebGL.
 * The browser is asked first, because three.js would write errors to the console on every computer
 * without a graphics card, where the still picture is the normal case.
 */
export function createRenderer(host: HTMLElement): WebGLRenderer {
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("webgl2", {
    alpha: true,
    antialias: true,
    failIfMajorPerformanceCaveat: true,
    powerPreference: "low-power",
  });
  if (!context) throw new Error("No usable WebGL.");
  const renderer = new WebGLRenderer({ canvas, context, alpha: true, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  canvas.style.display = "block";
  canvas.className = "absolute inset-0";
  host.append(canvas);
  return renderer;
}
