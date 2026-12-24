import { request, send } from "../../lib/api";
import type { components } from "../../lib/api-types";

type Schemas = components["schemas"];
export type Batch = Schemas["BatchOut"];
export type BatchLine = Schemas["BatchLine"];
export type BatchPage = Schemas["BatchPage"];

const RAW = "application/octet-stream";

/** Announce the files by name. Returns the ID of the batch they are then sent to. */
export async function createBatch(names: readonly string[]): Promise<string> {
  const body = { names: names.map((name) => name.slice(0, 200).toWellFormed()) };
  return ((await (await send("POST", "/analyses/batch", body)).json()) as Schemas["CreatedBatch"]).id;
}

export async function sendEmail(batchId: string, position: number, file: Blob): Promise<void> {
  await request(`/analyses?batch_id=${encodeURIComponent(batchId)}&position=${position}`, {
    method: "POST",
    headers: { "Content-Type": RAW },
    body: file,
  });
}

/** Returns the ID of the batch. */
export async function sendCsv(file: File): Promise<string> {
  const response = await request("/analyses/batch/csv", {
    method: "POST",
    headers: {
      "Content-Type": RAW,
      "X-File-Name": encodeURIComponent(file.name.slice(0, 200).toWellFormed()),
    },
    body: file,
  });
  return ((await response.json()) as Schemas["CreatedBatch"]).id;
}

export async function fetchBatch(id: string): Promise<Batch> {
  return (await (await request(`/batches/${encodeURIComponent(id)}`)).json()) as Batch;
}

export async function fetchMyBatches(offset: number, limit: number): Promise<BatchPage> {
  return (await (await request(`/batches?mine=true&offset=${offset}&limit=${limit}`)).json()) as BatchPage;
}

export const batchExportUrl = (id: string) => `/api/v1/exports/batches/${encodeURIComponent(id)}`;
