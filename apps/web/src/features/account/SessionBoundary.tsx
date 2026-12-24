import { useQueryClient } from "@tanstack/react-query";
import { lazy, Suspense, useEffect, useState, type ReactNode } from "react";
import { keys } from "../../shared/api/keys";
import { onOtherTab, onSignedOut } from "../../shared/api/signInKey";
import { QueryError } from "../../shared/ui/Feedback";
import { isSetupRequired, isSignedOut, useSession } from "./session";
import type { SignedIn } from "./types";

// Most visits need neither: not part of the first one.
const loadOverlay = () => import("./SignInOverlay");
const SignInOverlay = lazy(() => loadOverlay().then((m) => ({ default: m.SignInOverlay })));
const SetupScreen = lazy(() => import("./SetupScreen").then((m) => ({ default: m.SetupScreen })));

/**
 * What the app is behind: its pages show once somebody is signed in. When the session
 * ends, they stay as they are under the sign-in overlay; signed in again as the same person, they go on. As another
 * person, whether here or in another tab, the page loads again, empty: nobody sends another's draft under their name.
 */
export function SessionBoundary({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const { data, error: latest, refetch } = useSession();
  const [ended, setEnded] = useState(false);
  const person = data?.person;
  // Why nobody is signed in, also while that is asked again: the setup screen asks every few seconds.
  const [error, setError] = useState<unknown>(null);
  if (latest && latest !== error) setError(latest);

  // Whose page this is: the first person seen, for as long as it is open.
  const [owner, setOwner] = useState<number>();
  if (person && owner === undefined) setOwner(person.id);
  const another = person !== undefined && owner !== undefined && person.id !== owner;

  useEffect(() => {
    return onSignedOut(() => setEnded(true));
  }, []);
  // The overlay's code is loaded while signed in: when the session ends, a server updated meanwhile no longer has the
  // code this page was built with, and failing to load it would take the page and what was typed on it away.
  const signedIn = person !== undefined;
  useEffect(() => {
    if (signedIn) loadOverlay().catch(() => undefined);
  }, [signedIn]);
  useEffect(() => {
    return onOtherTab(() => {
      void refetch().then((session) => {
        if (!session.isSuccess) return;
        setEnded(false);
        void client.invalidateQueries();
      });
    });
  }, [client, refetch]);
  // Once the pages are gone from the screen: a form with unsaved changes would ask to stay.
  useEffect(() => {
    if (another) window.location.reload();
  }, [another]);

  function onSignedIn({ person, expires_at }: SignedIn) {
    client.setQueryData(keys.session, { person, expires_at });
    setEnded(false);
    if (owner === undefined || owner === person.id) void client.invalidateQueries();
  }

  if (another) return null;
  if (!person) {
    if (!error) return null;
    if (isSetupRequired(error))
      return (
        <Suspense fallback={null}>
          <SetupScreen />
        </Suspense>
      );
    if (!isSignedOut(error))
      return (
        <main className="mx-auto max-w-xl px-5 pt-20">
          <QueryError error={error} what="The session" />
        </main>
      );
  }
  return (
    <>
      {person && children}
      {(ended || !person) && (
        <Suspense fallback={null}>
          <SignInOverlay name={person?.name} onSignedIn={onSignedIn} />
        </Suspense>
      )}
    </>
  );
}
