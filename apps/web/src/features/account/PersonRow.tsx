import { useState, type FormEvent } from "react";
import { describeError } from "../../shared/api/errors";
import { LIMITS } from "../../shared/api/limits";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { MENU_ITEM, MoreMenu } from "../../shared/ui/MoreMenu";
import { useActionToast, useToast, type ToastOptions } from "../../shared/ui/Toast";
import { usePeopleMutations } from "./api";
import { ACCESS_LABEL, type Person, type PersonUpdate } from "./types";

/** Who was an admin has seen tokens of agents, and nothing records which. */
const TOKENS = "Give new tokens to the agents they set up: those they saw still work.";

/** A person, and what an admin may change of them, on the version shown: a stale one is refused, then loaded again.
 * `making`: a link is being made; a second one would end the first before it is seen. */
export function PersonRow({
  person,
  you,
  making,
  onReset,
}: {
  person: Person;
  you: boolean;
  making: boolean;
  onReset: () => void;
}) {
  const { update } = usePeopleMutations();
  const { run } = useActionToast();
  const [renaming, setRenaming] = useState(false);
  const [disabling, setDisabling] = useState(false);
  const nameId = `person-${person.id}`;
  const admin = person.access === "admin";
  const change = (data: Omit<PersonUpdate, "version">, done: string, options?: ToastOptions) =>
    run(() => update.mutateAsync({ id: person.id, version: person.version, ...data }), done, options);

  return (
    <li className="card flex flex-wrap items-center gap-3 p-4" aria-labelledby={nameId}>
      <div className="min-w-0 flex-1">
        <h3 id={nameId} className="flex items-center gap-2 font-semibold">
          <span className="truncate">{person.name}</span>
          {you && <span className="text-xs font-normal text-muted">you</span>}
          {person.disabled && <span className="chip text-[11px] text-fg-2">Disabled</span>}
        </h3>
        <p className="text-xs text-muted">{ACCESS_LABEL[person.access]}</p>
      </div>
      {renaming ? (
        <Rename person={person} onDone={() => setRenaming(false)} />
      ) : (
        <MoreMenu label={`Actions for ${person.name}`}>
          <button type="button" className={MENU_ITEM} onClick={() => setRenaming(true)}>
            Rename
          </button>
          <button
            type="button"
            className={MENU_ITEM}
            disabled={update.isPending}
            onClick={() =>
              void change(
                { access: admin ? "member" : "admin" },
                admin ? `${person.name} is a member now. ${TOKENS}` : `${person.name} is an admin now`,
                // It says what to do next, and nothing says it again: it stays until it is dismissed.
                admin ? { duration: null } : {},
              )
            }
          >
            {admin ? "Make a member" : "Make an admin"}
          </button>
          {!admin && !person.disabled && (
            <button type="button" className={MENU_ITEM} disabled={making} onClick={onReset}>
              New password link
            </button>
          )}
          {person.disabled ? (
            <button
              type="button"
              className={MENU_ITEM}
              disabled={update.isPending}
              onClick={() => void change({ disabled: false }, `${person.name} can sign in again`)}
            >
              Enable
            </button>
          ) : (
            <button type="button" className={`${MENU_ITEM} text-danger`} onClick={() => setDisabling(true)}>
              Disable
            </button>
          )}
        </MoreMenu>
      )}
      <ConfirmDialog
        open={disabling}
        title={`Disable ${person.name}?`}
        message={`They are signed out everywhere and cannot sign in. Their tasks and what they did stay under their name. You can enable them again.${admin ? ` ${TOKENS}` : ""}`}
        confirmText="Disable"
        busy={update.isPending}
        onCancel={() => setDisabling(false)}
        onConfirm={() => {
          setDisabling(false);
          void change({ disabled: true }, `${person.name} can no longer sign in`);
        }}
      />
    </li>
  );
}

function Rename({ person, onDone }: { person: Person; onDone: () => void }) {
  const [name, setName] = useState(person.name);
  const { update } = usePeopleMutations();
  const toast = useToast();
  function submit(event: FormEvent) {
    event.preventDefault();
    const newName = name.trim();
    // A refusal stays in the form, beside the name to change; a success says so, as every change does.
    update.mutate(
      { id: person.id, version: person.version, name: newName },
      {
        onSuccess: () => {
          toast(`${person.name} is ${newName} now`);
          onDone();
        },
      },
    );
  }
  return (
    <form onSubmit={submit} className="flex flex-wrap items-center gap-2" aria-label={`Rename ${person.name}`}>
      <input
        aria-label="Name"
        className="input w-44"
        maxLength={LIMITS.actorName}
        autoFocus
        required
        value={name}
        onChange={(e) => setName(e.target.value)}
      />
      <button type="submit" className="btn btn-primary btn-sm" disabled={update.isPending}>
        Save
      </button>
      <button type="button" className="btn btn-sm" onClick={onDone}>
        Cancel
      </button>
      {update.error && (
        <p role="alert" className="w-full text-[13px] text-danger">
          {describeError(update.error)}
        </p>
      )}
    </form>
  );
}
