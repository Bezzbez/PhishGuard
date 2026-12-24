import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router";
import { type AnalysisRequest, analyze } from "../../lib/api";
import { problemText } from "../../lib/leaving";
import { announce } from "./opening";

export type Examine = ReturnType<typeof useExamine>;

/** Submits emails and opens the saved result, unless the person has left the page that sent it. */
export function useExamine() {
  const navigate = useNavigate();
  // The server usually deletes the email after the analysis. This copy lives in this tab only, so that
  // an email attached to it can be examined next.
  const [last, setLast] = useState<{ id: string; request: AnalysisRequest } | null>(null);
  const { mutate, reset, isPending, variables, error } = useMutation({
    mutationFn: ({ request, here }: { request: AnalysisRequest; here: AbortSignal }) =>
      analyze(request, here),
    onSuccess: ({ id, isNew }, { request }) => {
      if (isNew) announce(id);
      setLast({ id, request });
      window.scrollTo(0, 0);
      void navigate(`/analyses/${id}`);
    },
  });
  return {
    start: (request: AnalysisRequest, here: AbortSignal) => mutate({ request, here }),
    reset,
    busy: isPending ? variables.request.name : null,
    error: problemText(error),
    last,
  };
}
