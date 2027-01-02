import { type FormEvent, useId } from "react";
import { LIMITS } from "../../../shared/api/limits";
import { FormAlert } from "../../../shared/ui/FormFields";
import { useToast } from "../../../shared/ui/Toast";
import { useVersionedForm } from "../../../shared/ui/useVersionedForm";
import { useSetLimits } from "../api";
import type { Model, Team } from "../types";

/** Every model a teammate can run on, the most able first. */
const MODELS = Object.keys({ fable: 1, opus: 1, sonnet: 1, haiku: 1 } satisfies Record<Model, 1>) as Model[];

interface Values {
  max: string;
  models: Model[];
}
const valuesOf = (team: Team | null): Values => ({
  max: String(team?.max_teammates ?? ""),
  models: MODELS.filter((m) => team?.models.includes(m)),
});

/** For an admin: how many teammates a PM may have at once, and on which models. The save button shows once something
 * is changed. */
export function TeamLimitsForm({ team, project }: { team: Team; project: number }) {
  const id = useId();
  const toast = useToast();
  const save = useSetLimits();
  const form = useVersionedForm({
    saved: { ...team, id: project },
    valuesOf,
    what: "project",
    save: async (base, { max, models }: Values) => ({
      ...(await save.mutateAsync({
        project,
        limits: { version: base?.version ?? team.version, max_teammates: Number(max), models },
      })),
      id: project,
    }),
    busy: save.isPending,
    diff: (mine, latest) => {
      const theirs = valuesOf(latest);
      return [
        { field: "Teammates at once", mine: mine.max, theirs: theirs.max },
        { field: "Models", mine: mine.models.join(", "), theirs: theirs.models.join(", ") },
      ].filter((row) => row.mine !== row.theirs);
    },
    onSaved: () => toast("Limits saved"),
  });
  const { max, models } = form.values;
  const count = Number(max);
  const problem =
    !Number.isInteger(count) || count < 1 || count > LIMITS.teammates
      ? `From 1 to ${LIMITS.teammates} teammates`
      : models.length === 0
        ? "Choose at least one model"
        : "";
  const saved = valuesOf(team);
  const changed = max !== saved.max || models.join() !== saved.models.join();

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!problem && !save.isPending) void form.submit();
  }

  return (
    <form noValidate onSubmit={submit} aria-label="Limits of the team" className="grid gap-3 px-4 py-5">
      <div className="flex flex-wrap gap-x-8 gap-y-4">
        <div className="grid gap-1.5">
          <label htmlFor={id} className="label">
            Teammates at once
          </label>
          <input
            id={id}
            type="number"
            min={1}
            max={LIMITS.teammates}
            className="input w-24"
            value={max}
            onChange={(e) => form.set({ max: e.target.value })}
          />
        </div>
        <fieldset>
          <legend className="label mb-1.5">Models they may use</legend>
          <div className="flex min-h-9 flex-wrap items-center gap-x-4 gap-y-2 text-[13px]">
            {MODELS.map((model) => (
              <label key={model} className="flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  className="size-4 accent-primary"
                  checked={models.includes(model)}
                  onChange={(e) =>
                    form.set({ models: MODELS.filter((m) => (m === model ? e.target.checked : models.includes(m))) })
                  }
                />
                {model}
              </label>
            ))}
          </div>
        </fieldset>
      </div>
      <p className="hint">
        {team.made} made so far, of {team.max_made} in the life of the project.
      </p>
      {changed && problem && <p className="field-error">{problem}</p>}
      <FormAlert message={form.error} />
      {changed && (
        <div>
          <button type="submit" className="btn btn-primary btn-sm" disabled={!!problem || save.isPending}>
            Save limits
          </button>
        </div>
      )}
      {form.dialog}
    </form>
  );
}
