import { type FormEvent, useId, useState } from "react";
import { describeError } from "../../../shared/api/errors";
import { LIMITS } from "../../../shared/api/limits";
import { Field, FormAlert } from "../../../shared/ui/FormFields";
import { Icon } from "../../../shared/ui/Icon";
import { useToast } from "../../../shared/ui/Toast";
import { useAddLead } from "../api";
import { ACTOR_NAME, NAME_RULE } from "../name";
import type { ProjectChoice } from "../types";

/** Add PM: the button, then the name of the agent that will lead the project. */
export function AddLead({ project }: { project: ProjectChoice }) {
  const id = useId();
  const add = useAddLead();
  const toast = useToast();
  const [name, setName] = useState<string | null>(null);
  const nameError = name && !ACTOR_NAME.test(name) ? NAME_RULE : "";

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!name || nameError || add.isPending) return;
    add.mutate({ project: project.id, name }, { onSuccess: () => toast(`${name} leads ${project.name}`) });
  }

  if (name === null)
    return (
      <button
        type="button"
        className="btn btn-primary"
        onClick={() => setName(project.code ? `${project.code.toLowerCase()}-pm` : "")}
      >
        <Icon name="plus" className="size-4" />
        Add PM
      </button>
    );
  return (
    <form onSubmit={submit} aria-label="Add PM" className="grid w-full gap-3">
      <Field id={id} label="Name" required error={nameError} hint="Shown on its tasks and in the history, as @name">
        <input
          id={id}
          className="input sm:max-w-80"
          value={name}
          maxLength={LIMITS.actorName}
          autoComplete="off"
          onChange={(e) => setName(e.target.value.trim())}
        />
      </Field>
      {add.error && <FormAlert message={describeError(add.error)} />}
      <div className="flex gap-2">
        <button type="submit" className="btn btn-primary" disabled={!name || !!nameError || add.isPending}>
          {add.isPending ? "Adding…" : "Add PM"}
        </button>
        <button type="button" className="btn" disabled={add.isPending} onClick={() => setName(null)}>
          Cancel
        </button>
      </div>
    </form>
  );
}
