import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useState } from "react";
import { ME } from "../../app/session";
import { SheetButton, SheetError } from "../../components/form";
import type { Me } from "../../lib/api";
import { CodeField } from "./CodeField";
import { RecoveryCodes, SecondStepSetup } from "./SecondStepSetup";
import {
  SECOND_STEP,
  type SecondStep,
  replaceRecoveryCodes,
  turnOffSecondStep,
  useSecondStep,
} from "./second-step";

export function AccountPage({ me }: { me: Me }) {
  const client = useQueryClient();
  const step = useSecondStep();
  const [settingUp, setSettingUp] = useState(false);
  const refresh = () => {
    setSettingUp(false);
    void client.invalidateQueries({ queryKey: ME });
    void client.invalidateQueries({ queryKey: SECOND_STEP });
  };
  return (
    <main className="mx-auto max-w-[1400px] px-4 pt-8 pb-24 sm:px-8">
      <h1 className="page-title">Your account</h1>
      <dl className="mt-8 grid gap-x-10 gap-y-5 border-y border-line py-5 sm:grid-cols-3">
        <Fact name="Name">{me.name}</Fact>
        <Fact name="Email address">{me.email}</Fact>
        <Fact name="Role">
          <span className="capitalize">{me.role}</span>
        </Fact>
      </dl>
      <p className="mt-3 text-sm text-muted">An administrator can change your role.</p>
      <section aria-labelledby="step-title" className="mt-14 grid gap-x-14 gap-y-8 lg:grid-cols-2">
        <div className="max-w-prose space-y-4 text-muted">
          <h2 id="step-title" className="section-title text-ink">
            Second sign-in step
          </h2>
          <p>
            After your password, PhishGuard also asks for a code from your phone. Someone who steals
            your password then still cannot sign in.
          </p>
          <p>
            It does not protect you on a fake sign-in page that passes your code on at once. Always
            check the address before you type it.
          </p>
          {step.data?.enabled && <Status step={step.data} />}
        </div>
        <div className="sheet self-start p-6 sm:p-8">
          {step.isPending && <p role="status">Loading…</p>}
          {step.isError && <SheetError>{step.error.message}</SheetError>}
          {step.data && (settingUp || !step.data.enabled) && (
            settingUp ? (
              <SecondStepSetup email={me.email} onDone={refresh} />
            ) : (
              <div className="space-y-6">
                <p className="font-medium">The second step is off.</p>
                <button
                  type="button"
                  onClick={() => setSettingUp(true)}
                  className="min-h-12 bg-sheet-ink px-6 font-medium text-sheet"
                >
                  Set it up
                </button>
              </div>
            )
          )}
          {step.data?.enabled && !settingUp && <Manage step={step.data} onChanged={refresh} />}
        </div>
      </section>
    </main>
  );
}

function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-sm text-muted">{name}</dt>
      <dd className="mt-1 break-words">{children}</dd>
    </div>
  );
}

function Status({ step }: { step: SecondStep }) {
  const left = step.recovery_codes_left;
  return (
    <p className={left < 3 ? "border-l-2 border-ink pl-4 font-medium text-ink" : "text-ink"}>
      {left === 0 ? "You have no recovery codes left." : `You have ${left} unused recovery ${left === 1 ? "code" : "codes"}.`}
      {left < 3 && " Create new ones, so that a lost phone does not lock you out."}
    </p>
  );
}

function Manage({ step, onChanged }: { step: SecondStep; onChanged: () => void }) {
  const [action, setAction] = useState<"codes" | "off" | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [code, setCode] = useState("");
  const run = useMutation({
    mutationFn: async () => (action === "off" ? turnOffSecondStep(code) : replaceRecoveryCodes(code)),
    onSuccess: (made) => {
      if (made) setCodes(made);
      else onChanged();
    },
    onError: () => setCode(""),
  });
  if (codes) {
    return (
      <RecoveryCodes
        codes={codes}
        onDone={() => {
          setCodes(null);
          setAction(null);
          setCode("");
          onChanged();
        }}
      />
    );
  }
  const choose = (next: "codes" | "off" | null) => {
    setAction(next);
    setCode("");
    run.reset();
  };
  const link = "min-h-12 font-medium underline underline-offset-4";
  if (!action) {
    return (
      <div className="space-y-6">
        <p className="font-medium">The second step is on.</p>
        <div className="flex flex-wrap gap-x-8 gap-y-2">
          <button type="button" onClick={() => choose("codes")} className={link}>
            Create new recovery codes
          </button>
          {!step.required && (
            <button type="button" onClick={() => choose("off")} className={link}>
              Turn it off
            </button>
          )}
        </div>
        {step.required && (
          <p className="text-sm text-sheet-muted">Your administrator requires it for everyone.</p>
        )}
        <p className="text-sm text-sheet-muted">
          New phone? {step.required ? "Ask an administrator to remove the step" : "Turn it off"}, then
          set it up again.
        </p>
      </div>
    );
  }
  const submit = (event: FormEvent) => {
    event.preventDefault();
    run.mutate();
  };
  return (
    <form onSubmit={submit} className="space-y-7">
      <p className="font-medium">
        {action === "off" ? "Turn off the second step" : "Replace all recovery codes"}
      </p>
      <CodeField label="6-digit code from the app" value={code} onChange={setCode} recovery />
      {run.isError && <SheetError>{run.error.message}</SheetError>}
      <div className="flex flex-wrap items-center gap-6">
        <SheetButton busy={run.isPending}>{action === "off" ? "Turn it off" : "Create new codes"}</SheetButton>
        <button type="button" onClick={() => choose(null)} className={link}>
          Cancel
        </button>
      </div>
    </form>
  );
}
