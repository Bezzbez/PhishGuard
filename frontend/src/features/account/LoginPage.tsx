import { type QueryClient, useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { setPerson, tellOtherTabs } from "../../app/session";
import { Field, SheetButton, SheetError, SheetPage } from "../../components/form";
import { ApiError, type Me, login, loginWithCode } from "../../lib/api";
import { CodeField } from "./CodeField";

function enter(client: QueryClient, me: Me) {
  setPerson(client, me);
  tellOtherTabs();
}

export function LoginPage() {
  const client = useQueryClient();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [needsCode, setNeedsCode] = useState(false);
  const [notice, setNotice] = useState("");
  const signIn = useMutation({
    mutationKey: ["login"],
    mutationFn: login,
    onSuccess: (me) => {
      setPassword("");
      setNotice("");
      if (me) enter(client, me);
      else setNeedsCode(true);
    },
    onError: () => setPassword(""),
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    signIn.mutate({ email, password });
  };
  // One page for both steps, so that the shield beside the form does not start again.
  return (
    <SheetPage title={needsCode ? "Now the code." : "Sign in to examine."}>
      {needsCode ? (
        <CodeStep
          onBack={(why) => {
            setNotice(why);
            setNeedsCode(false);
          }}
        />
      ) : (
        <form onSubmit={submit} className="space-y-7">
          <Field
            label="Email address"
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          <Field
            label="Password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          {signIn.isError ? (
            <SheetError>{signIn.error.message}</SheetError>
          ) : (
            notice && <SheetError>{notice}</SheetError>
          )}
          <SheetButton busy={signIn.isPending}>
            {signIn.isPending ? "Signing in…" : "Sign in"}
          </SheetButton>
          <p className="text-sm text-sheet-muted">
            No account, or a forgotten password? An administrator can send you a link.
          </p>
        </form>
      )}
    </SheetPage>
  );
}

function CodeStep({ onBack }: { onBack: (why: string) => void }) {
  const client = useQueryClient();
  const [code, setCode] = useState("");
  const send = useMutation({
    mutationKey: ["login"],
    mutationFn: loginWithCode,
    onSuccess: (me) => me && enter(client, me),
    onError: (error) => {
      setCode("");
      // The time between the two steps is over.
      if (error instanceof ApiError && error.status === 401) onBack(error.message);
    },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    send.mutate(code);
  };
  return (
    <form onSubmit={submit} className="space-y-7">
      <CodeField label="6-digit code from your authenticator app" value={code} onChange={setCode} recovery />
      {send.isError && <SheetError>{send.error.message}</SheetError>}
      <div className="flex flex-wrap items-center gap-6">
        <SheetButton busy={send.isPending}>{send.isPending ? "Checking…" : "Sign in"}</SheetButton>
        <button
          type="button"
          onClick={() => onBack("")}
          className="min-h-12 font-medium underline underline-offset-4"
        >
          Back
        </button>
      </div>
    </form>
  );
}
