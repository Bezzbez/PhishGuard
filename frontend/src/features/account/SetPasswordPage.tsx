import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { ME } from "../../app/session";
import { Field, SheetButton, SheetError, SheetPage } from "../../components/form";
import { choosePassword } from "../../lib/api";

export function SetPasswordPage() {
  // The token sits after the #, so browsers never send it in a page request. Opening another link in
  // the same tab changes only that part and does not load the page again.
  const token = useLocation().hash.slice(1);
  if (!token) {
    return (
      <SheetPage title="This link is incomplete.">
        <p>Copy the whole link that your administrator gave you, and open it again.</p>
      </SheetPage>
    );
  }
  return <PasswordForm key={token} token={token} />;
}

function PasswordForm({ token }: { token: string }) {
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [differs, setDiffers] = useState(false);
  const navigate = useNavigate();
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: choosePassword,
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ME });
      void navigate("/", { replace: true });
    },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    setDiffers(password !== repeat);
    if (password === repeat) save.mutate({ token, password });
  };
  return (
    <SheetPage title="Choose your password.">
      <form onSubmit={submit} className="space-y-7">
        <Field
          label="New password"
          hint="At least 12 characters. A few unrelated words work well."
          type="password"
          autoComplete="new-password"
          minLength={12}
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <Field
          label="Repeat it"
          type="password"
          autoComplete="new-password"
          required
          value={repeat}
          onChange={(e) => setRepeat(e.target.value)}
        />
        {differs && <SheetError>The two passwords are different.</SheetError>}
        {!differs && save.isError && <SheetError>{save.error.message}</SheetError>}
        <SheetButton busy={save.isPending}>Save the password</SheetButton>
        <p className="text-sm text-sheet-muted">You will then sign in with it.</p>
      </form>
    </SheetPage>
  );
}
