/** Fixtures of the account feature for tests. */
import type { Person, Session } from "./types";

export const makeSession = (person: Partial<Session["person"]> = {}): Session => ({
  person: { id: 1, name: "alice", access: "admin", version: 1, ...person },
  expires_at: "2027-01-01T00:00:00+00:00",
});

export const makePerson = (person: Partial<Person> = {}): Person => ({
  id: 1,
  name: "alice",
  access: "admin",
  disabled: false,
  version: 1,
  ...person,
});
