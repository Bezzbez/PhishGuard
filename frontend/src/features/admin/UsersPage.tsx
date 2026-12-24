import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { Choice } from "../../components/Choice";
import { Field, SheetButton, SheetError } from "../../components/form";
import { LoadingRows } from "../../components/Loading";
import { useSay } from "../../components/messages";
import { CopyButton, DangerButton } from "../../components/ui";
import {
  type Me,
  type Role,
  type User,
  changeUser,
  createPasswordLink,
  createUser,
  fetchUsers,
  removeSecondStep,
} from "../../lib/api";

const ROLES: { id: Role; label: string; can: string }[] = [
  { id: "viewer", label: "Viewer", can: "reads what is shared with them" },
  { id: "analyst", label: "Analyst", can: "examines emails" },
  { id: "administrator", label: "Administrator", can: "also manages users" },
];
const PAGE = 50;
const roleName = (role: Role) => ROLES.find((r) => r.id === role)?.label ?? role;
const day = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium" });

interface Link {
  name: string;
  token: string;
  hours: number;
}

export function UsersPage({ me }: { me: Me }) {
  const client = useQueryClient();
  const say = useSay();
  const [offset, setOffset] = useState(0);
  const [link, setLink] = useState<Link | null>(null);
  const users = useQuery({
    queryKey: ["users", offset],
    queryFn: () => fetchUsers(offset, PAGE),
    placeholderData: keepPreviousData,
  });
  const refresh = () => client.invalidateQueries({ queryKey: ["users"] });
  const change = useMutation({
    mutationFn: ({ user, ...body }: { user: User; role?: Role; is_active?: boolean }) => changeUser(user.id, body),
    onSuccess: (_, { user, role, is_active }) =>
      say(
        role
          ? `${user.name} is now ${role === "viewer" ? "a" : "an"} ${roleName(role).toLowerCase()}.`
          : `${user.name} ${is_active ? "can sign in again" : "is signed out and can no longer sign in"}.`,
      ),
    onSettled: refresh,
  });
  const reset = useMutation({
    mutationFn: async (user: User) => ({ user, link: await createPasswordLink(user.id) }),
    onSuccess: ({ user, link: made }) =>
      setLink({ name: user.name, token: made.token, hours: made.valid_hours }),
  });
  const removeStep = useMutation({
    mutationFn: (user: User) => removeSecondStep(user.id),
    onSuccess: (_, user) => say(`${user.name} now signs in with the password only.`),
    onSettled: refresh,
  });
  const problem = change.error ?? reset.error ?? removeStep.error;

  return (
    <main className="mx-auto max-w-[1400px] px-4 pt-8 pb-24 sm:px-8">
      <div className="flex flex-wrap items-baseline gap-x-6 gap-y-2">
        <h1 className="page-title">Users</h1>
        {users.data && (
          <p className="text-muted">
            {users.data.total.toLocaleString("en")} {users.data.total === 1 ? "person" : "people"}
          </p>
        )}
        <a href="#add-someone" className="ml-auto inline-flex min-h-11 items-center text-lens hover:underline lg:hidden">
          Add someone
        </a>
      </div>
      <p className="mt-5 max-w-2xl text-muted">
        Everyone chooses their own password through a link that you give them. PhishGuard does not send it.
      </p>
      {link && <NewLink key={link.token} link={link} onClose={() => setLink(null)} />}
      {problem && (
        <p role="alert" className="mt-6 problem">
          {problem.message}
        </p>
      )}
      <div className="mt-10 grid gap-x-16 gap-y-12 lg:grid-cols-[minmax(0,1fr)_24rem]">
        <section aria-label="All users">
          {users.isPending && <LoadingRows text="Loading users…" rows={4} />}
          {users.isError && (
            <p role="alert" className="problem">
              {users.error.message}
            </p>
          )}
          <ul className={users.data ? "border-t border-line" : ""}>
            {users.data?.items.map((user) => (
              <Row
                key={user.id}
                user={user}
                self={user.id === me.id}
                busy={change.isPending || reset.isPending || removeStep.isPending}
                onRole={(role) => change.mutate({ user, role })}
                onActive={(is_active) => change.mutate({ user, is_active })}
                onLink={() => reset.mutate(user)}
                onRemoveStep={() => removeStep.mutate(user)}
              />
            ))}
          </ul>
          {users.data && users.data.total > PAGE && (
            <div className="mt-6 flex items-center gap-6 text-sm">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset(offset - PAGE)}
                className="min-h-11 text-lens disabled:text-muted"
              >
                Previous
              </button>
              <span className="text-muted">
                {offset + 1} to {Math.min(offset + PAGE, users.data.total)} of {users.data.total}
              </span>
              <button
                type="button"
                disabled={offset + PAGE >= users.data.total}
                onClick={() => setOffset(offset + PAGE)}
                className="min-h-11 text-lens disabled:text-muted"
              >
                Next
              </button>
            </div>
          )}
        </section>
        <AddUser
          onCreated={(made) => {
            setLink(made);
            void refresh();
          }}
        />
      </div>
    </main>
  );
}

function Row({
  user,
  self,
  busy,
  onRole,
  onActive,
  onLink,
  onRemoveStep,
}: {
  user: User;
  self: boolean;
  busy: boolean;
  onRole: (role: Role) => void;
  onActive: (active: boolean) => void;
  onLink: () => void;
  onRemoveStep: () => void;
}) {
  const [asking, setAsking] = useState<"step" | "block" | null>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const close = () => {
    setAsking(null);
    // The question disappears, and the keyboard needs a place to go on.
    opener.current?.focus();
  };
  const ask = (what: "step" | "block", button: HTMLButtonElement) => {
    opener.current = button;
    setAsking(asking === what ? null : what);
  };
  const action = "min-h-11 text-lens hover:underline disabled:text-muted";
  return (
    <li className="border-b border-line py-5">
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className={`min-w-56 flex-1 ${user.is_active ? "" : "text-muted"}`}>
          <p className="font-medium break-words">
            {user.name}
            {self && <span className="font-normal text-muted"> (you)</span>}
          </p>
          <p className="font-mono text-sm break-all text-muted">{user.email}</p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Choice
            aria-label={`Role of ${user.name}`}
            value={user.role}
            busy={busy}
            locked={self || !user.is_active}
            save={(role) => ({ text: "Change role", name: `Change role of ${user.name} to ${roleName(role as Role)}` })}
            onSave={(role) => onRole(role as Role)}
          >
            {ROLES.map((r) => (
              <option key={r.id} value={r.id}>
                {r.label}
              </option>
            ))}
          </Choice>
        </div>
      </div>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-x-8 gap-y-1 text-sm">
        <ul aria-label={`State of ${user.name}`} className="flex flex-wrap items-center gap-x-5 gap-y-1">
          <State on={user.is_active && user.has_password}>
            {!user.is_active ? "Deactivated" : user.has_password ? "Can sign in" : "Has not chosen a password yet"}
          </State>
          <State on={user.second_step}>{user.second_step ? "Second sign-in step on" : "No second step"}</State>
          <li className="text-muted">Added {day.format(new Date(user.created_at))}</li>
        </ul>
        {!self && (
          <div className="flex flex-wrap gap-x-5">
            {user.is_active ? (
              <button
                type="button"
                disabled={busy}
                onClick={onLink}
                aria-label={`New password link for ${user.name}`}
                className={action}
              >
                New password link
              </button>
            ) : (
              <button
                type="button"
                disabled={busy}
                onClick={() => onActive(true)}
                aria-label={`Reactivate ${user.name}`}
                className={action}
              >
                Reactivate
              </button>
            )}
            {user.second_step && (
              <button
                type="button"
                disabled={busy}
                aria-expanded={asking === "step"}
                aria-label={`Lost phone of ${user.name}`}
                onClick={(e) => ask("step", e.currentTarget)}
                className={action}
              >
                Lost phone
              </button>
            )}
            {user.is_active && (
              <button
                type="button"
                disabled={busy}
                aria-expanded={asking === "block"}
                aria-label={`Deactivate ${user.name}`}
                onClick={(e) => ask("block", e.currentTarget)}
                className={action}
              >
                Deactivate
              </button>
            )}
          </div>
        )}
      </div>
      {asking === "step" && user.second_step && (
        <Question
          text={`${user.name} is signed out everywhere and then signs in with the password only. Make sure that the request really comes from them.`}
          cancel="Keep it"
          busy={busy}
          onCancel={close}
          onConfirm={() => {
            close();
            onRemoveStep();
          }}
        >
          Sign out {user.name} and remove the step
        </Question>
      )}
      {asking === "block" && user.is_active && (
        <Question
          text={`${user.name} is signed out everywhere and cannot sign in until you reactivate the account. Their emails and cases stay.`}
          cancel="Cancel"
          busy={busy}
          onCancel={close}
          onConfirm={() => {
            close();
            onActive(false);
          }}
        >
          Sign out and block {user.name}
        </Question>
      )}
    </li>
  );
}

/** A filled or empty mark, and always the words. */
function State({ on, children }: { on: boolean; children: ReactNode }) {
  return (
    <li className={`flex items-center gap-2 ${on ? "" : "text-muted"}`}>
      <span aria-hidden className={`size-2 rounded-full border ${on ? "border-ink bg-ink" : "border-muted"}`} />
      <span>{children}</span>
    </li>
  );
}

function Question({
  text,
  cancel,
  busy,
  onCancel,
  onConfirm,
  children,
}: {
  text: string;
  cancel: string;
  busy: boolean;
  onCancel: () => void;
  onConfirm: () => void;
  children: ReactNode;
}) {
  return (
    <div role="group" aria-label="Confirm" className="mt-3 border-l-2 border-ink pl-4">
      <p className="max-w-prose text-sm">{text}</p>
      <div className="mt-3 flex flex-wrap items-center gap-x-6 gap-y-2">
        <DangerButton confirms deletes={false} disabled={busy} onClick={onConfirm}>
          {children}
        </DangerButton>
        <button type="button" autoFocus onClick={onCancel} className="min-h-11 text-sm text-lens hover:underline">
          {cancel}
        </button>
      </div>
    </div>
  );
}

function AddUser({ onCreated }: { onCreated: (link: Link) => void }) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("analyst");
  const add = useMutation({
    mutationFn: createUser,
    onSuccess: (made) => {
      onCreated({ name: made.user.name, token: made.token, hours: made.valid_hours });
      setName("");
      setEmail("");
    },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    add.mutate({ name, email, role });
  };
  return (
    <form id="add-someone" onSubmit={submit} className="sheet scroll-mt-20 space-y-6 self-start p-6 sm:p-8">
      <h2 className="section-title">Add someone</h2>
      <Field label="Name" required maxLength={100} value={name} onChange={(e) => setName(e.target.value)} />
      <Field
        label="Email address"
        type="email"
        required
        maxLength={254}
        value={email}
        onChange={(e) => setEmail(e.target.value)}
      />
      <fieldset className="space-y-1">
        <legend className="mb-1 font-medium">Role</legend>
        {ROLES.map((r) => (
          <label key={r.id} className="flex min-h-9 items-center gap-3">
            <input
              type="radio"
              name="role"
              checked={role === r.id}
              onChange={() => setRole(r.id)}
              className="size-5 accent-sheet-ink"
            />
            <span>
              {r.label} <span className="text-sm text-sheet-muted">{r.can}</span>
            </span>
          </label>
        ))}
      </fieldset>
      {add.isError && <SheetError>{add.error.message}</SheetError>}
      <SheetButton busy={add.isPending}>Add and get a password link</SheetButton>
    </form>
  );
}

function NewLink({ link, onClose }: { link: Link; onClose: () => void }) {
  const url = `${window.location.origin}/set-password#${link.token}`;
  const box = useRef<HTMLElement>(null);
  // It is shown only once, so it must not appear out of sight.
  useEffect(() => {
    box.current?.focus({ preventScroll: true });
    box.current?.scrollIntoView({ block: "center" });
  }, []);
  return (
    <section ref={box} tabIndex={-1} role="status" className="arrive mt-8 border border-ink p-5 sm:p-7">
      <h2 className="section-title">Give {link.name} this link</h2>
      <p className="mt-2 max-w-prose text-muted">
        It works once, within {link.hours} hours, and is shown only now. Anyone who has it can set the password, so send
        it privately.
      </p>
      <p className="my-5 bg-raised p-4 font-mono text-sm break-all">{url}</p>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
        <CopyButton text={url} label="Copy the link" />
        <button type="button" onClick={onClose} className="min-h-11 text-sm text-lens hover:underline">
          Done
        </button>
      </div>
      <p className="mt-4 text-sm text-muted">
        {link.name} opens it, chooses a password and signs in. If the link gets lost, make a new one in the list.
      </p>
    </section>
  );
}
