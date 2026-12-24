import { useEffect, useId, useState, type FormEvent } from "react";
import { describeError } from "../../shared/api/errors";
import { ApiError } from "../../shared/api/http";
import { LIMITS } from "../../shared/api/limits";
import { Field, FormAlert } from "../../shared/ui/FormFields";
import { Logo } from "../../shared/ui/Logo";
import { useJoin, useLinkCheck } from "./api";
import { NewPasswordFields } from "./NewPasswordFields";
import { newPasswordProblem } from "./types";

/**
 * What an invite or a reset link opens: a name (invite only) and a password, then the app. The link's secret comes
 * after `#`, so that no server log has it; it leaves the address bar at once.
 */
export function JoinForm() {
  const id = useId();
  const [secret] = useState(() => window.location.hash.slice(1));
  const [values, setValues] = useState({ name: "", password: "", again: "" });
  const [problem, setProblem] = useState("");
  const join = useJoin();
  const link = useLinkCheck(secret);
  // A link that is gone says so before anything is typed; any other failure leaves the form, which asks again.
  const gone = link.error instanceof ApiError && link.error.code === "link_gone";
  useEffect(() => {
    window.history.replaceState(window.history.state, "", window.location.pathname);
  }, []);
  // The kind of link is written at the start of its secret (accounts/service.py).
  const invite = !secret.startsWith("reset-");

  function submit(event: FormEvent) {
    event.preventDefault();
    const wrong = newPasswordProblem(values.password, values.again, invite ? values.name : "");
    setProblem(wrong);
    if (wrong || join.isPending) return;
    join.mutate(
      { secret, password: values.password, name: invite ? values.name.trim() : undefined },
      // A new page: this browser may hold what another person read.
      { onSuccess: () => window.location.assign("/") },
    );
  }

  return (
    <main className="mx-auto max-w-sm px-5 py-16">
      <Logo />
      <h1 className="mt-6 text-base font-semibold">{invite ? "Join Orylunex" : "Set a new password"}</h1>
      {!secret ? (
        <p className="mt-1.5 text-[13px] text-fg-2">
          Open the link you were given again: this address is missing its last part.
        </p>
      ) : gone ? (
        <div className="mt-4">
          <FormAlert message={describeError(link.error)} />
        </div>
      ) : link.isPending ? (
        <p className="mt-1.5 text-[13px] text-muted">One moment…</p>
      ) : (
        <form onSubmit={submit} className="mt-4 grid gap-4" aria-label={invite ? "Join" : "Set a new password"}>
          {join.error && <FormAlert message={describeError(join.error)} />}
          {invite && (
            <Field id={`${id}-name`} label="Name" hint="One word, such as alice: others see it." showHint>
              <input
                id={`${id}-name`}
                className="input"
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                maxLength={LIMITS.actorName}
                autoFocus
                required
                value={values.name}
                onChange={(e) => setValues({ ...values, name: e.target.value })}
              />
            </Field>
          )}
          <NewPasswordFields
            password={values.password}
            again={values.again}
            problem={problem}
            onChange={(next) => setValues({ ...values, ...next })}
          />
          <button type="submit" className="btn btn-primary w-full" disabled={join.isPending}>
            {join.isPending ? "One moment…" : invite ? "Join" : "Set the password"}
          </button>
        </form>
      )}
    </main>
  );
}
