import { useNavigate } from "react-router";
import { useProjects } from "../features/projects";
import { useFollowWaiting, useNotifyWaiting } from "../features/questions";
import { mayLeave } from "../shared/lib/popGuard";
import { scoped } from "../shared/lib/projectParam";

/** Shows nothing on the page: follows how much waits, and tells through the browser when it is more, by the project's
 * name. Its code comes after the first visit's. */
export function WaitingWatch() {
  const { data: projects } = useProjects();
  const navigate = useNavigate();
  useFollowWaiting();
  useNotifyWaiting(
    // A hidden tab does not read the projects again: one made since has no name here yet, one renamed its old name.
    (scope) => (scope === "none" ? "Home" : (projects?.find((p) => p.id === scope)?.name ?? "Orylunex")),
    (scope) => {
      // What a dialog shows may be shown once, as a token: then the tab only comes to the front.
      if (document.querySelector("dialog[open]")) return;
      const to = scoped("/waiting", scope);
      if (mayLeave(to)) void navigate(to);
    },
  );
  return null;
}
