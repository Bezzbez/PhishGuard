import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { DangerButton } from "../../components/ui";
import { formatTime } from "../../lib/time";
import { deleteOriginal, originalKey, useExamineAgain, useOriginal } from "./originals-api";

/** Examine a kept original again. Shows nothing when no original is kept. */
export function Reexamine({ analysisId }: { analysisId: string }) {
  const [asking, setAsking] = useState(false);
  const client = useQueryClient();
  const original = useOriginal(analysisId);
  const again = useExamineAgain(analysisId);
  const remove = useMutation({
    mutationFn: () => deleteOriginal(analysisId),
    // Also after a refusal: it may have expired or been deleted by someone else.
    onSettled: () => client.invalidateQueries({ queryKey: originalKey(analysisId) }),
  });
  if (remove.isSuccess) {
    return <p role="status" className="text-sm text-muted">The original kept here was deleted.</p>;
  }
  if (original.isError) {
    return (
      <p role="alert" className="text-sm text-muted">
        Could not check whether the original email is kept.
      </p>
    );
  }
  const problem = remove.error?.message ?? again.error;
  if (!original.data?.kept_until) {
    return problem ? <p role="alert" className="text-sm problem">{problem}</p> : null;
  }
  const until = original.data.kept_until;
  return (
    <div role="group" aria-label="The original email" className="flex flex-wrap items-center gap-x-4">
      {asking ? (
        <>
          <p className="text-sm">
            Delete the original kept here? This result stays, but the email can only be examined
            again from here after a new upload. Copies kept with other results of the same email
            stay until their own date.
          </p>
          <DangerButton
            confirms
            disabled={remove.isPending}
            onClick={() => remove.mutate()}
          >
            Delete the original
          </DangerButton>
          <button
            type="button"
            autoFocus
            disabled={remove.isPending}
            onClick={() => setAsking(false)}
            className="min-h-11 text-sm text-lens hover:underline"
          >
            Keep the original
          </button>
        </>
      ) : (
        <>
          <p className="text-sm text-muted">
            Original kept until <time dateTime={until}>{formatTime(until)}</time>
          </p>
          {again.busy ? (
            <p role="status" className="flex min-h-11 items-center text-sm text-lens">
              Examining it again…
            </p>
          ) : (
            <button
              type="button"
              onClick={() => again.start()}
              className="min-h-11 text-sm text-lens hover:underline"
            >
              Examine again
            </button>
          )}
          {original.data.can_delete && !again.busy && (
            <DangerButton onClick={() => setAsking(true)}>Delete the original</DangerButton>
          )}
        </>
      )}
      {problem && <p role="alert" className="text-sm problem">{problem}</p>}
    </div>
  );
}
