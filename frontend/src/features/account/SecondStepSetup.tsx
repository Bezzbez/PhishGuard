import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Field, SheetButton, SheetError } from "../../components/form";
import { CodeField } from "./CodeField";
import {
  type NewSecondStep,
  confirmSecondStep,
  inGroups,
  qrPath,
  startSecondStep,
} from "./second-step";

/** Password, then the QR code and a first code, then the recovery codes. For the light sheet. */
export function SecondStepSetup({ email, onDone }: { email: string; onDone: () => void }) {
  const [made, setMade] = useState<NewSecondStep | null>(null);
  const [recovery, setRecovery] = useState<string[] | null>(null);
  if (recovery) return <RecoveryCodes codes={recovery} onDone={onDone} />;
  if (made) return <Scan made={made} onConfirmed={setRecovery} onBack={() => setMade(null)} />;
  return <AskPassword email={email} onStarted={setMade} />;
}

function AskPassword({ email, onStarted }: { email: string; onStarted: (made: NewSecondStep) => void }) {
  const [password, setPassword] = useState("");
  const start = useMutation({ mutationFn: startSecondStep, onSuccess: onStarted, onError: () => setPassword("") });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    start.mutate(password);
  };
  return (
    <form onSubmit={submit} className="space-y-7">
      <p>
        You need an authenticator app on your phone, such as Google Authenticator, Microsoft
        Authenticator or Aegis.
      </p>
      {/* Tells password managers whose password this is. */}
      <input type="text" name="username" autoComplete="username" value={email} readOnly hidden />
      <Field
        label="Your password"
        hint="To make sure that it is you."
        type="password"
        autoComplete="current-password"
        required
        value={password}
        onChange={(e) => setPassword(e.target.value)}
      />
      {start.isError && <SheetError>{start.error.message}</SheetError>}
      <SheetButton busy={start.isPending}>Continue</SheetButton>
    </form>
  );
}

function Scan({
  made,
  onConfirmed,
  onBack,
}: {
  made: NewSecondStep;
  onConfirmed: (codes: string[]) => void;
  onBack: () => void;
}) {
  const [code, setCode] = useState("");
  const confirm = useMutation({ mutationFn: confirmSecondStep, onSuccess: onConfirmed, onError: () => setCode("") });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    confirm.mutate(code);
  };
  const size = made.qr.length;
  return (
    <form onSubmit={submit} className="space-y-7">
      <p className="font-medium">1. In the app, add an account and scan this.</p>
      <svg
        role="img"
        aria-label="QR code for the authenticator app"
        viewBox={`-4 -4 ${size + 8} ${size + 8}`}
        shapeRendering="crispEdges"
        className="w-56 bg-white"
      >
        <path d={qrPath(made.qr)} fill="#000" />
      </svg>
      <div>
        <p className="text-sm text-sheet-muted">You cannot scan it? Type this key into the app:</p>
        <p className="mt-1 font-mono break-words">{inGroups(made.secret)}</p>
      </div>
      <CodeField label="2. Enter the 6-digit code that the app shows" value={code} onChange={setCode} />
      {confirm.isError && <SheetError>{confirm.error.message}</SheetError>}
      <div className="flex flex-wrap items-center gap-6">
        <SheetButton busy={confirm.isPending}>Turn it on</SheetButton>
        <button type="button" onClick={onBack} className="min-h-12 font-medium underline underline-offset-4">
          Back
        </button>
      </div>
    </form>
  );
}

export function RecoveryCodes({ codes, onDone }: { codes: string[]; onDone: () => void }) {
  const [copied, setCopied] = useState<"no" | "yes" | "failed">("no");
  const copy = () =>
    navigator.clipboard.writeText(codes.join("\n")).then(
      () => setCopied("yes"),
      () => setCopied("failed"),
    );
  return (
    <section aria-labelledby="recovery-title" className="space-y-6">
      <h2 id="recovery-title" className="section-title">
        Save your recovery codes
      </h2>
      <p>
        If you lose your phone, one of these signs you in instead of the app. Each works once.{" "}
        <strong className="font-semibold">They are shown only now.</strong> Keep them in a password
        manager or on paper, not on the same phone.
      </p>
      <ul className="grid gap-x-8 gap-y-1 font-mono sm:grid-cols-2">
        {codes.map((code) => (
          <li key={code}>{code}</li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-6">
        <button
          type="button"
          onClick={() => void copy()}
          className="min-h-12 font-medium underline underline-offset-4"
        >
          <span aria-live="polite">
            {copied === "yes" ? "Copied" : copied === "failed" ? "Could not copy" : "Copy all"}
          </span>
        </button>
        <button type="button" onClick={onDone} className="min-h-12 bg-sheet-ink px-6 font-medium text-sheet">
          I have saved them
        </button>
      </div>
    </section>
  );
}
