import { useQuery } from "@tanstack/react-query";
import type { components } from "../../lib/api-types";
import { request, send } from "../../lib/api";

type Schemas = components["schemas"];
export type SecondStep = Schemas["SecondStep"];
export type NewSecondStep = Schemas["NewSecondStep"];

export const SECOND_STEP = ["second-step"] as const;

export function useSecondStep() {
  return useQuery({
    queryKey: SECOND_STEP,
    queryFn: async () => (await (await request("/auth/second-step")).json()) as SecondStep,
  });
}

export async function startSecondStep(password: string): Promise<NewSecondStep> {
  return (await (await send("POST", "/auth/second-step", { password })).json()) as NewSecondStep;
}

export async function confirmSecondStep(code: string): Promise<string[]> {
  return codesOf(await send("POST", "/auth/second-step/confirm", { code }));
}

export async function replaceRecoveryCodes(code: string): Promise<string[]> {
  return codesOf(await send("POST", "/auth/second-step/recovery-codes", { code }));
}

export async function turnOffSecondStep(code: string): Promise<void> {
  await send("POST", "/auth/second-step/off", { code });
}

async function codesOf(response: Response): Promise<string[]> {
  return ((await response.json()) as Schemas["RecoveryCodes"]).codes;
}

/** Draws the dark squares of a QR code, given as rows of "0" and "1", as one SVG path. */
export function qrPath(rows: readonly string[]): string {
  return rows
    .flatMap((row, y) =>
      [...row.matchAll(/1+/g)].map((run) => `M${run.index} ${y}h${run[0].length}v1h-${run[0].length}z`),
    )
    .join("");
}

/** The secret in groups of four, which are easier to type. */
export const inGroups = (secret: string) => secret.match(/.{1,4}/g)?.join(" ") ?? "";
