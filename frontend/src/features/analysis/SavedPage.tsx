import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { LoadingPage } from "../../components/Loading";
import { useSay } from "../../components/messages";
import { DangerButton } from "../../components/ui";
import { ApiError, type SavedAnalysis, deleteAnalysis } from "../../lib/api";
import { useWhileHere } from "../../lib/leaving";
import { formatTime } from "../../lib/time";
import { EmailReport } from "../reports/ReportButton";
import { SeenBefore } from "../indicators/SeenBefore";
import { analysisQuery } from "./analysis-query";
import { Casework } from "./Casework";
import { Reexamine } from "./Reexamine";
import { Result } from "./Result";
import { useExamineAgain, useOriginal } from "./originals-api";
import type { Examine } from "./useExamine";

export function SavedPage({ examine, viewer }: { examine: Examine; viewer: boolean }) {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const saved = useQuery(analysisQuery(id));
  const original = useOriginal(id, !viewer);
  const again = useExamineAgain(id);
  const here = useWhileHere(id);
  const { reset } = examine;
  // An old error does not belong to the next analysis.
  useEffect(() => reset, [reset, id]);
  if (saved.isPending) return <LoadingPage text="Loading the analysis…" />;
  // Keep showing what is loaded when only a later refresh fails.
  if (!saved.data || (saved.error instanceof ApiError && saved.error.status === 404)) {
    return (
      <main className="mx-auto max-w-[1400px] px-4 py-14 sm:px-8">
        <h1 className="page-title">This analysis cannot be shown.</h1>
        <p role="alert" className="mt-4 text-muted">
          {saved.error?.message}
        </p>
      </main>
    );
  }
  const upload = examine.last?.id === id ? examine.last.request : null;
  const busy = examine.busy !== null || again.busy;
  const problem = examine.error ?? again.error;
  // Attached emails are counted from the outermost one, so only its own result can open them.
  const uploadOpens = upload !== null && upload.embeddedIndex === undefined;
  const openAttached = uploadOpens
    ? (embeddedIndex: number) => examine.start({ ...upload, embeddedIndex }, here())
    : original.data?.can_open_attached
      ? again.start
      : null;
  return (
    <>
      <div className="mx-auto flex max-w-[1400px] flex-wrap items-center gap-x-6 gap-y-2 px-4 pt-5 sm:px-8">
        <p className="min-w-0 flex-1 basis-64 text-sm text-muted">
          <span className="block truncate font-mono text-ink">{saved.data.name}</span>
          Examined by {saved.data.submitted_by},{" "}
          <time dateTime={saved.data.created_at}>{formatTime(saved.data.created_at)}</time>
        </p>
        {!viewer && <Reexamine key={`again-${id}`} analysisId={id} />}
        <EmailReport key={`report-${id}`} analysis={saved.data} viewer={viewer} />
        {saved.data.can_delete && <DeleteButton key={id} analysis={saved.data} />}
        {!viewer && (
          <>
            <a href="#decision" className="flex min-h-11 items-center text-sm text-lens hover:underline">
              Record your decision
            </a>
            <button
              type="button"
              onClick={() => void navigate("/")}
              className="min-h-11 shrink-0 bg-lens px-4 text-sm font-semibold text-bench hover:bg-ink"
            >
              Examine another
            </button>
          </>
        )}
      </div>
      {busy && (
        <p role="status" className="mx-auto max-w-[1400px] px-4 pt-4 text-lens sm:px-8">
          Reading the attached email…
        </p>
      )}
      {problem && (
        <p role="alert" className="problem mx-4 mt-4 sm:mx-8">
          Not analyzed. {problem}
        </p>
      )}
      <Result
        key={id}
        id={id}
        result={saved.data.result}
        onOpenEmbedded={busy ? null : openAttached}
      >
        {!viewer && <SeenBefore analysisId={id} />}
        <Casework analysis={saved.data} viewer={viewer} />
      </Result>
    </>
  );
}

function DeleteButton({ analysis }: { analysis: SavedAnalysis }) {
  const [asking, setAsking] = useState(false);
  const client = useQueryClient();
  const navigate = useNavigate();
  const say = useSay();
  const remove = useMutation({
    mutationFn: () => deleteAnalysis(analysis.id),
    onSuccess: async () => {
      say("The analysis was deleted.");
      await navigate("/history", { replace: true });
      client.removeQueries({ queryKey: ["analysis", analysis.id] });
      void client.invalidateQueries({ queryKey: ["history"] });
    },
  });
  if (!asking) {
    return (
      <DangerButton onClick={() => setAsking(true)}>Delete the analysis</DangerButton>
    );
  }
  return (
    <div role="group" aria-label="Confirm deletion" className="flex flex-wrap items-center gap-x-4">
      <p role={remove.isError ? "alert" : undefined} className="text-sm">
        {remove.error?.message ?? "Delete this analysis for good?"}
        {!remove.error &&
          analysis.cases.length > 0 &&
          ` It is also part of ${analysis.cases.map((c) => `case ${c.number}`).join(", ")}.`}
      </p>
      <DangerButton
        confirms
        disabled={remove.isPending}
        onClick={() => remove.mutate()}
      >
        Delete it
      </DangerButton>
      <button
        type="button"
        autoFocus
        disabled={remove.isPending}
        onClick={() => setAsking(false)}
        className="min-h-11 text-sm text-lens hover:underline"
      >
        Keep it
      </button>
    </div>
  );
}
