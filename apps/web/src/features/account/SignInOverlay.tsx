import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { describeError } from "../../shared/api/errors";
import { Field, FormAlert } from "../../shared/ui/FormFields";
import { Logo } from "../../shared/ui/Logo";
import { useSignIn } from "./api";
import type { SignedIn } from "./types";

/**
 * Asks to sign in, over the page. `name`: whose session ended, when the page was already in use. It cannot be closed:
 * there is nothing to do without a session.
 */
export function SignInOverlay({ name: whose, onSignedIn }: { name?: string; onSignedIn: (s: SignedIn) => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const textId = useId();
  const [name, setName] = useState(whose ?? "");
  const [password, setPassword] = useState("");
  const signIn = useSignIn();
  useEffect(() => {
    // Modal: over the page and over a dialog open on it, and the focus stays inside.
    if (!ref.current?.open) ref.current?.showModal();
  }, []);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!signIn.isPending) signIn.mutate({ name, password }, { onSuccess: onSignedIn });
  }

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      aria-describedby={whose ? textId : undefined}
      onCancel={(event) => event.preventDefault()}
      // A browser closes it anyway at the second Escape.
      onClose={() => ref.current?.showModal()}
      className={`m-auto w-[min(400px,calc(100vw-32px))] rounded-xl border border-line bg-surface p-6 text-fg shadow-lg ${
        whose ? "" : "backdrop:bg-bg"
      }`}
    >
      <Logo />
      <h2 id={titleId} className="mt-4 text-base font-semibold">
        {whose ? "Sign in again" : "Sign in"}
      </h2>
      {whose && (
        <p id={textId} className="mt-1.5 text-[13px] text-fg-2">
          Your session has ended. Sign in to go on: what you typed on this page is kept if you sign in as the same
          person.
        </p>
      )}
      <form onSubmit={submit} className="mt-4 grid gap-4">
        {signIn.error && <FormAlert message={describeError(signIn.error)} />}
        <Field id={`${titleId}-name`} label="Name">
          <input
            id={`${titleId}-name`}
            className="input"
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            autoFocus={!whose}
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </Field>
        <Field id={`${titleId}-password`} label="Password">
          <input
            id={`${titleId}-password`}
            type="password"
            className="input"
            autoComplete="current-password"
            autoFocus={!!whose}
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </Field>
        <button type="submit" className="btn btn-primary w-full" disabled={signIn.isPending}>
          {signIn.isPending ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </dialog>
  );
}
