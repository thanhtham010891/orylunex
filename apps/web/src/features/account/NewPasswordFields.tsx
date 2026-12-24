import { useId } from "react";
import { Field } from "../../shared/ui/FormFields";

/** A new password, typed twice. `problem`: what is wrong with it, once the form was sent. */
export function NewPasswordFields({
  password,
  again,
  problem,
  onChange,
}: {
  password: string;
  again: string;
  problem: string;
  onChange: (next: { password?: string; again?: string }) => void;
}) {
  const id = useId();
  return (
    <>
      <Field id={`${id}-new`} label="New password" error={problem} hint="12 to 128 characters." showHint>
        <input
          id={`${id}-new`}
          type="password"
          className="input"
          autoComplete="new-password"
          aria-invalid={!!problem}
          aria-describedby={problem ? `${id}-new-error` : undefined}
          required
          value={password}
          onChange={(e) => onChange({ password: e.target.value })}
        />
      </Field>
      <Field id={`${id}-again`} label="The same password again">
        <input
          id={`${id}-again`}
          type="password"
          className="input"
          autoComplete="new-password"
          required
          value={again}
          onChange={(e) => onChange({ again: e.target.value })}
        />
      </Field>
    </>
  );
}
