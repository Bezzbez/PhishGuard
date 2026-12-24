/** New results of this tab that nobody has seen yet. Each one opens with a short movement, once. */
const unseen = new Set<string>();

export const announce = (id: string) => void unseen.add(id);
export const isUnseen = (id: string) => unseen.has(id);
export const markSeen = (id: string) => void unseen.delete(id);

/** The time between two findings, so that the whole opening stays under one second. */
export const openingStep = (findings: number) => Math.min(90, Math.floor(540 / Math.max(1, findings)));
