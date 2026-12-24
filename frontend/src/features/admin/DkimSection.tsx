import { type FormEvent, useState } from "react";
import { Field, SheetButton, SheetError } from "../../components/form";
import type { Options } from "../../lib/api";
import { FORM, useSaveOptions } from "./options";
import { Risk, Saved, Setting, SheetCheckbox } from "./parts";

const listOf = (text: string) => text.split(/[\s,]+/).filter(Boolean);

export function DkimSection({ options }: { options: Options }) {
  const [on, setOn] = useState(options.dkim_lookup);
  const [servers, setServers] = useState(options.dns_servers.join(", "));
  const save = useSaveOptions();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    save.mutate(
      { dkim_lookup: on, dns_servers: listOf(servers) },
      { onSuccess: (saved) => setServers(saved.dns_servers.join(", ")) },
    );
  };
  const asked = options.dns_servers.join(", ");
  return (
    <Setting
      id="dkim-title"
      title="Check DKIM signatures online"
      now={options.dkim_lookup ? `on, and asks ${asked}` : "off, no lookup is made"}
      explains={
        <>
          <p>
            A DKIM signature proves which domain signed an email. Checking it needs the domain’s public key, which is
            published in DNS.
          </p>
          <p className="text-ink">
            When this is on, PhishGuard asks your DNS server for the key of every signed email. What leaves this server is
            the signing domain and the key’s name, nothing else.
          </p>
          <Risk>
            an attacker who runs that domain can see the request, and may learn that their email is being examined. They
            can use a key name made for one recipient, which tells them whose email it is.
          </Risk>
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
          Look up DKIM keys
        </SheetCheckbox>
        <Field
          label="DNS server"
          hint="IP address of your organization’s DNS server. Separate up to three with commas."
          value={servers}
          autoComplete="off"
          spellCheck={false}
          onChange={(e) => {
            setServers(e.target.value);
            save.reset();
          }}
        />
        <div className="flex flex-wrap items-center gap-4">
          <SheetButton busy={save.isPending}>Save</SheetButton>
          <Saved changed={on !== options.dkim_lookup || listOf(servers).join(", ") !== asked}>
            {save.isSuccess &&
              (save.data.dkim_lookup ? "Saved. Lookups are on for new analyses." : "Saved. Lookups are off.")}
          </Saved>
        </div>
        {save.isError && <SheetError>{save.error.message}</SheetError>}
      </form>
    </Setting>
  );
}
