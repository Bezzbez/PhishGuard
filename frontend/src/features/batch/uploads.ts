import { useSyncExternalStore } from "react";
import { ApiError } from "../../lib/api";
import { sendEmail } from "./api";

/*
 * Uploads live outside the pages, so they continue while the analyst looks at a first result.
 * The files stay in the memory of this tab until the server has them.
 */

const AT_ONCE = 3;
const WAIT_FOR_ROOM = 3000;

export interface Uploads {
  /** Positions that are on their way or waiting for their turn. */
  pending: ReadonlySet<number>;
  /** Why an upload failed, by position. */
  failed: ReadonlyMap<number, string>;
}

interface Task {
  batchId: string;
  position: number;
  file: Blob;
}

const NONE: Uploads = { pending: new Set(), failed: new Map() };
const states = new Map<string, Uploads>();
const failedTasks = new Map<string, Task[]>();
const listeners = new Set<() => void>();
const queue: Task[] = [];
let running = 0;
// Rises when the files of the person who was signed in must be forgotten.
let round = 0;

function update(batchId: string, change: (pending: Set<number>, failed: Map<number, string>) => void) {
  const old = states.get(batchId) ?? NONE;
  const next = { pending: new Set(old.pending), failed: new Map(old.failed) };
  change(next.pending, next.failed);
  if (next.pending.size || next.failed.size) states.set(batchId, next);
  else states.delete(batchId);
  const busy = [...states.values()].some((s) => s.pending.size > 0);
  // Adding the same listener again has no effect.
  if (busy) window.addEventListener("beforeunload", warn);
  else window.removeEventListener("beforeunload", warn);
  for (const listener of listeners) listener();
}

function warn(event: BeforeUnloadEvent) {
  event.preventDefault();
}

function add(tasks: readonly Task[]) {
  const batchId = tasks[0]?.batchId;
  if (batchId === undefined) return;
  queue.push(...tasks);
  update(batchId, (pending, failed) => {
    for (const { position } of tasks) {
      pending.add(position);
      failed.delete(position);
    }
  });
  while (running < AT_ONCE && queue.length > 0) void work();
}

async function work() {
  running += 1;
  const mine = round;
  for (let task = queue.shift(); task; task = queue.shift()) {
    const { batchId, position } = task;
    const problem = await deliver(task);
    if (mine !== round) return;
    if (problem !== null) failedTasks.set(batchId, [...(failedTasks.get(batchId) ?? []), task]);
    update(batchId, (pending, failed) => {
      pending.delete(position);
      if (problem !== null) failed.set(position, problem);
    });
  }
  running -= 1;
}

/** Returns null when the server has the file, or refused it for good and noted why. */
async function deliver({ batchId, position, file }: Task): Promise<string | null> {
  const mine = round;
  while (mine === round) {
    try {
      await sendEmail(batchId, position, file);
      return null;
    } catch (error) {
      if (!(error instanceof ApiError)) return "The file could not be read.";
      if (error.status === 413) return null;
      if (error.status !== 429) return error.message;
      // The queue is full. The worker makes room, so the same file is sent again.
      await new Promise((resolve) => setTimeout(resolve, WAIT_FOR_ROOM));
    }
  }
  return null;
}

/** The session ended. The next person must not send, retry or see these files. */
export function forgetUploads() {
  round += 1;
  running = 0;
  queue.length = 0;
  failedTasks.clear();
  states.clear();
  window.removeEventListener("beforeunload", warn);
  for (const listener of listeners) listener();
}

export function startUploads(batchId: string, files: readonly Blob[]) {
  add(files.map((file, position) => ({ batchId, position, file })));
}

export function retryUploads(batchId: string) {
  const tasks = failedTasks.get(batchId) ?? [];
  failedTasks.delete(batchId);
  add(tasks);
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export const uploadsOf = (batchId: string): Uploads => states.get(batchId) ?? NONE;

export const useUploads = (batchId: string) =>
  useSyncExternalStore(subscribe, () => uploadsOf(batchId));
