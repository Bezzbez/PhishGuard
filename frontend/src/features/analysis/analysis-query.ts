import { queryOptions } from "@tanstack/react-query";
import { fetchAnalysis } from "../../lib/api";

/** One saved analysis, for its page and for the preview beside a list. */
export const analysisQuery = (id: string) =>
  queryOptions({
    queryKey: ["analysis", id],
    queryFn: () => fetchAnalysis(id),
    staleTime: 30_000,
    retry: false,
  });
