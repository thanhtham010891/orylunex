import { useMutation, useQuery } from "@tanstack/react-query";
import { ApiError, json, request, send } from "../../shared/api/http";
import { keys, useInvalidateAll } from "../../shared/api/keys";
import { keepSignInKey } from "../../shared/api/signInKey";
import type { components } from "../../shared/api/schema";
import type { LinkCreate, NewLink, OpenLink, Person, PersonUpdate, SignedIn } from "./types";

type Actor = components["schemas"]["ActorOut"];

export const accountApi = {
  signIn: (name: string, password: string) => json<SignedIn>("/api/session", send("POST", { name, password })),
  signOut: () => request("/api/session", send("DELETE")),
  changePassword: (current: string, next: string) =>
    request("/api/session/password", send("PUT", { current, new: next })),
  /** `name`: for an invite link only. */
  join: (secret: string, password: string, name?: string) =>
    json<SignedIn>("/api/join", send("POST", { secret, password, name })),
  /** Refused with 409 `link_gone` when the link no longer works. */
  checkLink: (secret: string) => request("/api/join/check", send("POST", { secret })),
  actors: () => json<Actor[]>("/api/actors"),
  update: (id: number, data: PersonUpdate) => json<Person>(`/api/people/${id}`, send("PATCH", data)),
  links: () => json<OpenLink[]>("/api/people/links"),
  makeLink: (data: LinkCreate) => json<NewLink>("/api/people/links", send("POST", data)),
  withdraw: (id: number) => request(`/api/people/links/${id}`, send("DELETE")),
};

/** Signs in, and keeps the key every request sends from then on. */
export const useSignIn = () =>
  useMutation({
    mutationFn: async ({ name, password }: { name: string; password: string }) => {
      const signedIn = await accountApi.signIn(name, password);
      keepSignInKey(signedIn.key);
      return signedIn;
    },
  });

/** Whether a link still works, asked once as its page opens: nothing is typed for a link that is gone. */
export const useLinkCheck = (secret: string) =>
  useQuery({
    queryKey: keys.joinLink,
    queryFn: async () => {
      await accountApi.checkLink(secret);
      return true;
    },
    enabled: secret !== "",
    staleTime: Infinity,
  });

/** Opens an invite or a reset link, which signs in. */
export const useJoin = () =>
  useMutation({
    mutationFn: async ({ secret, password, name }: { secret: string; password: string; name?: string }) => {
      const signedIn = await accountApi.join(secret, password, name);
      keepSignInKey(signedIn.key);
      return signedIn;
    },
  });

/** Ends the session, here and on the server; one that is over already is no failure. */
export const useSignOut = () =>
  useMutation({
    mutationFn: async () => {
      try {
        await accountApi.signOut();
      } catch (err) {
        if (!(err instanceof ApiError && err.status === 401)) throw err;
      }
      keepSignInKey(null);
    },
  });

export const useChangePassword = () =>
  useMutation({
    mutationFn: ({ current, next }: { current: string; next: string }) => accountApi.changePassword(current, next),
  });

/** Every person, disabled ones too, by name. */
export function usePeople() {
  return useQuery({
    queryKey: keys.actors,
    queryFn: accountApi.actors,
    select: (actors): Person[] =>
      actors.flatMap(({ id, name, kind, access, disabled = false, version }) =>
        kind === "human" && access && version !== undefined ? [{ id, name, access, disabled, version }] : [],
      ),
  });
}

export const useOpenLinks = () => useQuery({ queryKey: keys.links, queryFn: accountApi.links });

export function usePeopleMutations() {
  const invalidate = useInvalidateAll();
  return {
    update: useMutation({
      mutationFn: ({ id, ...data }: PersonUpdate & { id: number }) => accountApi.update(id, data),
      onSettled: invalidate,
    }),
    // Not awaited: a link is shown once, as soon as it is there, whatever the lists take.
    makeLink: useMutation({ mutationFn: accountApi.makeLink, onSettled: () => void invalidate() }),
    withdraw: useMutation({ mutationFn: accountApi.withdraw, onSettled: invalidate }),
  };
}
