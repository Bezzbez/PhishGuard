import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type Options, changeOptions, fetchOptions } from "../../lib/api";

/** The light sheet that holds the form of one setting. */
export const FORM = "sheet space-y-6 self-start p-6 sm:p-8";

export const OPTIONS = ["options"] as const;

/** Save some settings and leave the others as they are now. */
export function useSaveOptions() {
  const client = useQueryClient();
  return useMutation({
    // Read them first: another administrator may have changed them since this page was opened.
    mutationFn: async (change: Partial<Options>) =>
      changeOptions({ ...(await fetchOptions()), ...change }),
    onSuccess: (saved) => client.setQueryData(OPTIONS, saved),
  });
}
