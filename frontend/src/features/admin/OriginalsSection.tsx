import { Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Field, SheetButton, SheetError } from "../../components/form";
import type { Options } from "../../lib/api";
import { FORM, useSaveOptions } from "./options";
import { Risk, Saved, Setting } from "./parts";

const inDays = (days: number) => (days === 1 ? "1 day" : `${days} days`);

export function OriginalsSection({ options }: { options: Options }) {
  const [text, setText] = useState(String(options.original_days));
  const [asking, setAsking] = useState(false);
  const save = useSaveOptions();
  const days = Number(text);
  const store = () => save.mutate({ original_days: days }, { onSettled: () => setAsking(false) });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (days < options.original_days) setAsking(true);
    else store();
  };
  return (
    <Setting
      id="originals-title"
      title="Keep uploaded emails"
      now={
        options.original_days === 0
          ? "off, each email is deleted after its analysis"
          : `on, for ${inDays(options.original_days)}`
      }
      explains={
        <>
          <p>
            Normally PhishGuard deletes an email as soon as it is analyzed. Keep it for some days if you want to examine
            it again without a new upload, for example after an update of the rules.
          </p>
          <p className="text-ink">
            What is kept is the complete email: its text, attachments, addresses and other personal data. Every analyst
            can examine it again. Nobody can download it, and nothing leaves this server.
          </p>
          <Risk>
            the emails are stored in the database without encryption. Anyone who can read the database or its backups can
            read them.
          </Risk>
          <p>
            A lower number also applies to emails that are already kept: older ones are deleted at once, and 0 deletes all
            of them. A higher number applies to new emails only.
          </p>
        </>
      }
    >
      <form onSubmit={submit} className={FORM}>
        <Field
          label="Days to keep an email"
          hint="From 0 to 90. With 0, no email is kept."
          type="number"
          min={0}
          max={90}
          step={1}
          required
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            setAsking(false);
            save.reset();
          }}
        />
        {asking ? (
          <div role="group" aria-label="Confirm deletion" className="space-y-4 border-t border-sheet-ink pt-5">
            <p className="font-medium">
              {days === 0
                ? "All kept emails will be deleted now."
                : `Kept emails older than ${inDays(days)} will be deleted now.`}{" "}
              They cannot be brought back. The results stay.
            </p>
            <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
              {/* DangerButton is made for the dark page. This is its look on the light sheet. */}
              <button
                type="button"
                disabled={save.isPending}
                onClick={store}
                className="inline-flex min-h-12 items-center gap-2 bg-sheet-ink px-5 font-medium text-sheet disabled:opacity-60"
              >
                <Trash2 size={16} aria-hidden className="shrink-0" />
                Delete them and save
              </button>
              <button
                type="button"
                autoFocus
                disabled={save.isPending}
                onClick={() => {
                  setText(String(options.original_days));
                  setAsking(false);
                }}
                className="min-h-12 font-medium underline underline-offset-4"
              >
                Do not change it
              </button>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-4">
            <SheetButton busy={save.isPending}>Save</SheetButton>
            <Saved changed={text !== String(options.original_days)}>
              {save.isSuccess &&
                (save.data.original_days === 0
                  ? "Saved. No email is kept."
                  : `Saved. New emails are kept for ${inDays(save.data.original_days)}.`)}
            </Saved>
          </div>
        )}
        {save.isError && <SheetError>{save.error.message}</SheetError>}
      </form>
    </Setting>
  );
}
