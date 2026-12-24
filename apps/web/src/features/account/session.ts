/** Who is signed in: apart from the rest of accounts (api.ts), which the first visit does not need. */
import { useQuery } from "@tanstack/react-query";
import { ApiError, json } from "../../shared/api/http";
import { keys } from "../../shared/api/keys";
import type { Session } from "./types";

/** No person has a password yet: the command line sets the first one up. */
export const isSetupRequired = (error: unknown) => error instanceof ApiError && error.code === "setup_required";

/** Nobody is signed in in this browser. */
export const isSignedOut = (error: unknown) => error instanceof ApiError && error.code === "signed_out";

const SETUP_CHECK_MS = 3_000;

/** Who is signed in; an error `signed_out` or `setup_required` when nobody is. */
export const useSession = () =>
  useQuery({
    queryKey: keys.session,
    queryFn: ({ signal }) => json<Session>("/api/session", { signal }),
    // The setup screen gives way once the admin is set up.
    refetchInterval: (query) => (isSetupRequired(query.state.error) ? SETUP_CHECK_MS : false),
  });

/** The signed-in person, as far as this browser knows: undefined until the session is read. */
export const usePerson = () => useSession().data?.person;

/** Whether to show what only an admin may do; the server refuses it to a member anyway. */
export const useIsAdmin = () => usePerson()?.access !== "member";
