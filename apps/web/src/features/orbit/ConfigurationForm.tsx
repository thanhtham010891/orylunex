import { type FormEvent, useRef, useState } from "react";
import { formatDateTime } from "../../shared/lib/format";
import { FormActions, FormAlert } from "../../shared/ui/FormFields";
import { useToast } from "../../shared/ui/Toast";
import { useVersionedForm } from "../../shared/ui/useVersionedForm";
import { problemsOf, useSaveOrbitConfiguration } from "./api";
import { conflictRows } from "./conflictRows";
import { linesOf } from "./lineNow";
import { Notes } from "./Notes";
import type { Note, OrbitConfiguration } from "./types";

const TEXT = "orbit-configuration";
const HINT = `${TEXT}-hint`;
const WRONG = `${TEXT}-wrong`;

/** Edits the text of `orbit.toml`. The server checks it: with something wrong in it, it is not saved, and each problem
 * leads to its line. */
export function ConfigurationForm({ configuration }: { configuration: OrbitConfiguration }) {
  const toast = useToast();
  const save = useSaveOrbitConfiguration(configuration.id);
  const field = useRef<HTMLTextAreaElement>(null);
  /** The text the last save was refused for, and why; null when it was not. */
  const [refused, setRefused] = useState<{ text: string; problems: Note[] } | null>(null);

  const form = useVersionedForm({
    saved: configuration,
    valuesOf: (saved) => ({ text: saved?.text ?? "" }),
    what: "configuration",
    save: (base, { text }) => save.mutateAsync({ text, version: base?.version ?? 0 }),
    busy: save.isPending,
    diff: ({ text }, latest) => conflictRows(text, latest.text),
    onSaved: () => {
      setRefused(null);
      toast("Configuration saved");
    },
    onError: (err) => {
      const problems = problemsOf(err);
      setRefused(problems && { text, problems });
      return problems !== null;
    },
    onReload: () => setRefused(null),
  });
  const { text } = form.values;
  // Back at what is saved, or at what another admin saved: the refused text is gone.
  if (refused && refused.text !== text && text === configuration.text) setRefused(null);

  function goTo(line: number) {
    const lines = linesOf(text); // the field has "\n" alone between them, whatever the text has
    const start = lines.slice(0, line - 1).reduce((sum, l) => sum + l.length + 1, 0);
    field.current?.focus();
    field.current?.setSelectionRange(start, start + (lines[line - 1]?.length ?? 0));
  }

  function startFromExample() {
    form.set({ text: example });
    field.current?.focus(); // the button is gone
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!save.isPending) void form.submit();
  }

  const { version, updated_at, updated_by, problems, suggestions, example } = configuration;
  const saved = { about: configuration.text, now: text };
  return (
    <form aria-label="Orbit configuration" className="grid gap-4 p-6 max-sm:p-4" onSubmit={submit}>
      <div className="grid gap-1.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <label htmlFor={TEXT} className="label">
            orbit.toml
          </label>
          {!text && (
            <button type="button" className="btn btn-sm" onClick={startFromExample}>
              Start from an example
            </button>
          )}
        </div>
        <p id={HINT} className="text-xs text-muted">
          How a team of agents works on this project: the repository, the tests, the limits. Written in TOML.
        </p>
        <textarea
          ref={field}
          id={TEXT}
          className="input font-mono text-xs leading-5"
          rows={22}
          wrap="off"
          spellCheck={false}
          autoCapitalize="off"
          autoCorrect="off"
          aria-invalid={!!refused}
          aria-describedby={refused ? `${HINT} ${WRONG}` : HINT}
          value={text}
          onChange={(event) => form.set({ text: event.target.value })}
        />
        {version > 0 && (
          <p className="text-xs text-muted">
            Saved {formatDateTime(updated_at)}
            {updated_by && ` by ${updated_by.name}`}
          </p>
        )}
      </div>
      {/* Next to Save: on a phone, what is above the text is out of sight. */}
      <FormAlert message={form.error} />
      {refused ? (
        <Notes
          id={WRONG}
          title="Not saved. This was found:"
          notes={refused.problems}
          about={refused.text}
          now={text}
          wrong
          goTo={goTo}
        />
      ) : (
        <>
          <Notes title="Orbit cannot start with the saved text:" notes={problems} {...saved} wrong goTo={goTo} />
          <Notes title="Suggestions for the saved text" notes={suggestions} {...saved} goTo={goTo} />
        </>
      )}
      <FormActions>
        <button type="submit" className="btn btn-primary" disabled={save.isPending}>
          {save.isPending ? "Saving…" : "Save"}
        </button>
      </FormActions>
      {form.dialog}
    </form>
  );
}
