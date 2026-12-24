import type { components } from "../../shared/api/schema";
import { LIMITS } from "../../shared/api/limits";

/** The account types of the API, generated from its OpenAPI document (shared/api/schema.d.ts). */
type Schemas = components["schemas"];

export type SignedInPerson = Schemas["PersonOut"];
export type Session = Schemas["SessionOut"];
export type SignedIn = Schemas["SignedInOut"];
export type OpenLink = Schemas["LinkOut"];
export type NewLink = Schemas["NewLinkOut"];
export type LinkCreate = Schemas["LinkCreate"];
export type PersonUpdate = Schemas["PersonUpdate"];
/** A person as Settings → People shows them. */
export type Person = Schemas["ManagedPersonOut"];

/** What is wrong with a new password (the server checks it again), or "" when nothing is. */
export function passwordProblem(password: string, name: string): string {
  // As the server counts: characters, one form of each accent.
  const length = [...password.normalize("NFC")].length;
  if (length < LIMITS.passwordMin || length > LIMITS.password)
    return `A password has ${LIMITS.passwordMin} to ${LIMITS.password} characters.`;
  if (password.trim().toLowerCase() === name.trim().toLowerCase()) return "A password cannot be your name.";
  return "";
}

/** The same for a new password typed twice. */
export const newPasswordProblem = (password: string, again: string, name: string) =>
  passwordProblem(password, name) || (password === again ? "" : "The two passwords are not the same.");

export const ACCESS_LABEL: Record<Person["access"], string> = { admin: "Admin", member: "Member" };
