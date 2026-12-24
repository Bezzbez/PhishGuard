import { useEffect } from "react";
import { useWhileHere } from "../../lib/leaving";
import { useStartBatch } from "../batch/useStartBatch";
import { Intake } from "./Intake";
import type { Examine } from "./useExamine";

export function AnalysisPage({ examine }: { examine: Examine }) {
  const batch = useStartBatch();
  const here = useWhileHere();
  const { reset } = examine;
  // An old error should not greet the next visit.
  useEffect(() => reset, [reset]);
  return (
    <Intake
      onSubmit={(request) => {
        batch.reset();
        examine.start(request, here());
      }}
      onSeveral={(files) => {
        reset();
        batch.start(files);
      }}
      busy={examine.busy ?? batch.busy}
      several={batch.busy !== null}
      error={examine.error ?? batch.error}
    />
  );
}
