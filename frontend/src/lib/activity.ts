/** Pages that refresh by themselves must not keep a forgotten session alive. */

const QUIET_AFTER = 60_000;
let lastInput = Date.now();

const note = () => {
  lastInput = Date.now();
};
for (const kind of ["pointerdown", "pointermove", "keydown", "wheel", "touchstart"]) {
  window.addEventListener(kind, note, { passive: true, capture: true });
}

/** True when nobody has touched the page for a minute. */
export const isUnattended = () => Date.now() - lastInput > QUIET_AFTER;
