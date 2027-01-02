import type { OrbitCode, OrbitMilestone } from "./types";
import { quoted } from "./words";

/** A new folder with the code. Each part only after the one before: the folder may be there, with older code. */
export const clone = ({ copy_path, branch }: OrbitCode, of = branch, folder = "orbit-code") =>
  `git clone --branch ${quoted(of)} ${quoted(copy_path)} ${folder} && cd ${folder}`;

/** Why orbit did not merge an approved milestone into the repository that it made. */
export function whyHeld({ branch, copy_path }: OrbitCode, { held, of, conflicts }: OrbitMilestone): string {
  switch (held) {
    case "conflict":
      return `Orbit could not merge it into ${branch}: both changed ${conflicts.join(", ") || "the same lines"}.`;
    case "earlier":
      return of.length === 1
        ? `Orbit does not merge it yet. It holds work of #${of[0]}, which nobody approved. Once that is approved too, orbit merges both. If it is in the trash, restore it first.`
        : `Orbit does not merge it yet. It holds work of ${of.map((m) => `#${m}`).join(", ")}, which nobody approved. Once all of them are approved, orbit merges them. Restore first what is in the trash.`;
    case "behind":
      return `Orbit does not merge it. It holds work of ${of.map((m) => `#${m}`).join(", ")}, which is not merged either.`;
    case "failed":
      return "Orbit could not merge it. The log says why.";
    case "undone":
      return `It was merged into ${branch} and taken out again, so orbit does not merge it any more.`;
    case "refused":
      return `An admin refused to merge it, or refused new commits of ${branch}.${copy_path ? " While orbit runs, Fetch now on the Orbit page asks again." : ""}`;
    case "asked":
      return "Before orbit merges it, an admin has to answer a question.";
    case "":
      return "";
  }
}
