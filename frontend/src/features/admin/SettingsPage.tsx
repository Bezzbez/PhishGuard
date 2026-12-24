import { useQuery } from "@tanstack/react-query";
import { Loading } from "../../components/Loading";
import { fetchOptions } from "../../lib/api";
import { DkimSection } from "./DkimSection";
import { OriginalsSection } from "./OriginalsSection";
import { SecondStepSection } from "./SecondStepSection";
import { OPTIONS } from "./options";

export function SettingsPage() {
  const options = useQuery({ queryKey: OPTIONS, queryFn: fetchOptions, refetchOnWindowFocus: false });
  return (
    <main className="mx-auto max-w-[1400px] px-4 pt-8 pb-24 sm:px-8">
      <h1 className="page-title">Settings</h1>
      <p className="mt-5 max-w-2xl text-muted">
        These apply to everyone who uses this PhishGuard. A change counts only after its own Save button, and the audit
        log records it.
      </p>
      {options.isPending && (
        <Loading text="Loading the settings…">
          <div className="mt-10 space-y-10">
            {[0, 1, 2].map((i) => (
              <div key={i} className="grid gap-16 border-t border-line pt-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,28rem)]">
                <div className="h-44 bg-raised" />
                <div className="h-44 bg-raised" />
              </div>
            ))}
          </div>
        </Loading>
      )}
      {options.isError && (
        <p role="alert" className="mt-10 problem">
          {options.error.message}
        </p>
      )}
      {options.data && (
        <div className="mt-10 border-b border-line">
          <SecondStepSection options={options.data} />
          <DkimSection options={options.data} />
          <OriginalsSection options={options.data} />
        </div>
      )}
    </main>
  );
}
