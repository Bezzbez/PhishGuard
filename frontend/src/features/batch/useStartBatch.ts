import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { createBatch, sendCsv } from "./api";
import { emails, isCsv, problemWith } from "./batch";
import { startUploads } from "./uploads";

/** Submits several files, or one CSV file, and opens the page of the batch. */
export function useStartBatch() {
  const navigate = useNavigate();
  const client = useQueryClient();
  const { mutate, reset, isPending, variables, error } = useMutation({
    mutationFn: async (files: readonly File[]) => {
      const problem = problemWith(files);
      if (problem) throw new Error(problem);
      const [first] = files;
      if (first && isCsv(first)) return sendCsv(first);
      const id = await createBatch(files.map((f) => f.name));
      startUploads(id, files);
      return id;
    },
    onSuccess: () => client.invalidateQueries({ queryKey: ["batches"] }),
  });
  const [first] = variables ?? [];
  return {
    start: (files: readonly File[]) => mutate(files, {
        // Not called when the person has left the page, so it never pulls them back.
        onSuccess: (id) => {
          window.scrollTo(0, 0);
          void navigate(`/batches/${id}`);
        },
      }),
    reset,
    busy: isPending && first ? (isCsv(first) ? first.name : emails(variables?.length ?? 0)) : null,
    error: error?.message ?? null,
  };
}
