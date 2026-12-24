import { type FormEvent, useState } from "react";
import { SheetButton, SheetError } from "../../components/form";
import type { Options } from "../../lib/api";
import { FORM, useSaveOptions } from "./options";
import { Saved, Setting, SheetCheckbox } from "./parts";

export function SecondStepSection({ options }: { options: Options }) {
  const [on, setOn] = useState(options.require_second_step);
  const save = useSaveOptions();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    save.mutate({ require_second_step: on });
  };
  return (
    <Setting
      id="require-title"
      title="Require a second sign-in step"
      now={options.require_second_step ? "required for everyone" : "each person decides"}
      explains={
        <>
          <p>
            Signing in then needs a password and a code from a phone. Everyone can turn this on for themselves on their
            account page, by clicking their name.
          </p>
          <p className="text-ink">
            When you require it, people who do not have it yet cannot do anything else until they have set it up. This
            also applies to people who are signed in now. Nothing leaves this server.
          </p>
        </>
      }
    >
      <form onSubmit={submit} className={FORM}>
        <SheetCheckbox
          checked={on}
          onChange={(next) => {
            setOn(next);
            save.reset();
          }}
        >
          Require it for everyone
        </SheetCheckbox>
        <div className="flex flex-wrap items-center gap-4">
          <SheetButton busy={save.isPending}>Save</SheetButton>
          <Saved changed={on !== options.require_second_step}>
            {save.isSuccess &&
              (save.data.require_second_step
                ? "Saved. Everyone needs a second step now."
                : "Saved. Everyone chooses for themselves.")}
          </Saved>
        </div>
        {save.isError && <SheetError>{save.error.message}</SheetError>}
      </form>
    </Setting>
  );
}
