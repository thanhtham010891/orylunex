import type { ConflictRow } from "../../shared/ui/ConflictDialog";
import type { Project, ProjectColor, ProjectInput } from "./types";

/* The values, validation and conflict display of the project form. */

export interface ProjectValues {
  name: string;
  /** Empty in a new project: the server makes one from the name. */
  code: string;
  /** Of a new project only: a saved one's is edited on its page. */
  description?: string;
  color: ProjectColor;
}

export type ProjectErrors = Partial<Record<"name" | "code", string>>;

/** A project's code as projects/models.py checks it, once upper-cased. */
const CODE_PATTERN = /^[A-Z][A-Z0-9-]{1,9}$/;

export const colorName = (color: ProjectColor) => color.charAt(0).toUpperCase() + color.slice(1);

export const projectValues = (project: Project | null): ProjectValues => ({
  name: project?.name ?? "",
  code: project?.code ?? "",
  description: project ? undefined : "",
  color: project?.color ?? "indigo",
});

/** `editing`: a saved project keeps a code, so it cannot be emptied. */
export function validateProject(values: ProjectValues, editing = false): ProjectErrors {
  const errors: ProjectErrors = {};
  if (!values.name.trim()) errors.name = "Name is required.";
  const code = values.code.trim().toUpperCase();
  if (!code && editing) errors.code = "Code is required.";
  else if (code && !CODE_PATTERN.test(code))
    errors.code = "2 to 10 letters A-Z, digits or '-', starting with a letter.";
  return errors;
}

/** What the form sends: an empty code is left out, for the server to make one, and so is what the form does not show. */
export function projectInput(values: ProjectValues): ProjectInput {
  const code = values.code.trim().toUpperCase();
  const { name, description, color } = values;
  return { name, color, ...(description !== undefined && { description }), ...(code && { code }) };
}

/** Form values that differ from the latest saved project. */
export function projectConflictRows(mine: ProjectValues, theirs: Project): ConflictRow[] {
  const rows: ConflictRow[] = [];
  const add = (field: string, a: string, b: string) => a !== b && rows.push({ field, mine: a, theirs: b });
  add("Name", mine.name.trim(), theirs.name);
  add("Code", mine.code.trim().toUpperCase(), theirs.code);
  add("Color", colorName(mine.color), colorName(theirs.color));
  return rows;
}
