import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { components } from "../../lib/api-types";
import { type Examined, request, send, waitForResult } from "../../lib/api";
import { problemText, useWhileHere } from "../../lib/leaving";
import { announce } from "./opening";

type Schemas = components["schemas"];
type Original = Schemas["OriginalOut"];

async function fetchOriginal(id: string): Promise<Original> {
  return (await (await request(`/analyses/${encodeURIComponent(id)}/original`)).json()) as Original;
}

export async function deleteOriginal(id: string): Promise<void> {
  await send("DELETE", `/analyses/${encodeURIComponent(id)}/original`);
}

async function examineAgain(id: string, embeddedIndex: number | null, here: AbortSignal): Promise<Examined> {
  const body: Schemas["Examination"] = { embedded_index: embeddedIndex };
  const response = await send("POST", `/analyses/${encodeURIComponent(id)}/examinations`, body);
  return waitForResult((await response.json()) as Schemas["Submission"], here);
}

async function fetchRetention(): Promise<Schemas["Retention"]> {
  return (await (await request("/retention")).json()) as Schemas["Retention"];
}

/** Whether uploaded emails are kept, and for how long. Not for viewers. */
export function useRetention() {
  return useQuery({ queryKey: ["retention"], queryFn: fetchRetention });
}

export const originalKey = (id: string) => ["original", id] as const;

/** Whether the original of this analysis is kept. Viewers may not ask. */
export function useOriginal(id: string, enabled = true) {
  return useQuery({ queryKey: originalKey(id), queryFn: () => fetchOriginal(id), enabled });
}

/** Examines a kept original again, or an email attached to it, and opens the new result. */
export function useExamineAgain(id: string) {
  const navigate = useNavigate();
  const here = useWhileHere(id);
  const { mutate, isPending, error, variables } = useMutation({
    mutationFn: (what: { id: string; embeddedIndex: number | null; here: AbortSignal }) =>
      examineAgain(what.id, what.embeddedIndex, what.here),
  });
  // The page stays mounted when it shows another analysis. Do not carry an old error over.
  const current = variables?.id === id;
  return {
    start: (embeddedIndex: number | null = null) =>
      mutate(
        { id, embeddedIndex, here: here() },
        {
          // Not called when the person has left the page, so it never pulls them back.
          onSuccess: ({ id: newId, isNew }) => {
            if (isNew) announce(newId);
            window.scrollTo(0, 0);
            void navigate(`/analyses/${newId}`);
          },
        },
      ),
    busy: current && isPending,
    error: current ? problemText(error) : null,
  };
}
