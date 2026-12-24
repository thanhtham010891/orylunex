import { useId, useState, type FormEvent } from "react";
import { describeError } from "../../shared/api/errors";
import { Field, FormAlert } from "../../shared/ui/FormFields";
import { useToast } from "../../shared/ui/Toast";
import { useChangePassword } from "./api";
import { NewPasswordFields } from "./NewPasswordFields";
import { newPasswordProblem, type SignedInPerson } from "./types";

const EMPTY = { current: "", password: "", again: "" };

/** One's own password, changed by giving the current one: one's other sessions end, this one stays. */
export function ChangePassword({ person }: { person: SignedInPerson }) {
  const id = useId();
  const [values, setValues] = useState(EMPTY);
  const [problem, setProblem] = useState("");
  const change = useChangePassword();
  const toast = useToast();

  function submit(event: FormEvent) {
    event.preventDefault();
    const wrong = newPasswordProblem(values.password, values.again, person.name);
    setProblem(wrong);
    if (wrong || change.isPending) return;
    change.mutate(
      { current: values.current, next: values.password },
      {
        onSuccess: () => {
          setValues(EMPTY);
          toast("Password changed: your other sessions have ended");
        },
      },
    );
  }

  return (
    <form onSubmit={submit} className="grid max-w-sm gap-4" aria-label="Change your password">
      {change.error && <FormAlert message={describeError(change.error)} />}
      {/* Tells a password manager whose password this is. */}
      <input type="text" autoComplete="username" value={person.name} readOnly hidden />
      <Field id={`${id}-current`} label="Current password">
        <input
          id={`${id}-current`}
          type="password"
          className="input"
          autoComplete="current-password"
          required
          value={values.current}
          onChange={(e) => setValues({ ...values, current: e.target.value })}
        />
      </Field>
      <NewPasswordFields
        password={values.password}
        again={values.again}
        problem={problem}
        onChange={(next) => setValues({ ...values, ...next })}
      />
      <div>
        <button type="submit" className="btn btn-primary" disabled={change.isPending}>
          {change.isPending ? "Changing…" : "Change password"}
        </button>
      </div>
    </form>
  );
}
