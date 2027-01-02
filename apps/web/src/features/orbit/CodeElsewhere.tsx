import { useOrbit } from "./api";
import { Mono } from "./Code";
import { clone } from "./codeWords";
import { Command } from "./Command";

/** Under what an agent asks about a task or a milestone: how to get its code, for an admin. */
export function TaskCode({ project, task }: { project: number; task: number }) {
  const code = useOrbit(project, { watched: false }).data?.code;
  if (!code) return null;
  const milestone = code.merged.includes(task) || code.milestones.some((m) => m.task === task);
  if (!milestone && !code.tasks.includes(task)) return null;
  const what = milestone ? "milestone" : "task";
  if (!code.copy_path) return <p className="mb-2 text-[13px] text-muted">An admin can get the code of this {what}.</p>;
  return (
    <details className="mb-2 text-[13px]">
      <summary className="w-fit cursor-pointer font-medium text-primary">See the code of this {what}</summary>
      <div className="mt-2 grid gap-2 text-fg-2">
        <p>In a terminal on the machine of Orylunex, this makes a folder with the code as the team left it:</p>
        <Command>{clone(code, `orylunex/${milestone ? "m" : "task"}-${task}`, `${what}-${task}`)}</Command>
      </div>
    </details>
  );
}

/** For who deletes a project: what orbit leaves on the machine, and what is nowhere else. */
export function LeftBehind({ project }: { project: number }) {
  const { data, error } = useOrbit(project, { watched: false });
  const code = data?.code;
  if (!data && !error) return <p className="mb-5 text-[13px] text-muted">Looking whether orbit has code of it…</p>;
  if (!data || data.away)
    return (
      <p className="mb-5 text-[13px] text-warning">
        Orbit does not answer, so nobody can tell whether it has code of this project that is nowhere else. Look into{" "}
        <Mono>{`~/.orylunex-workspaces/${project}`}</Mono> on the machine of Orylunex first.
      </p>
    );
  if (!code?.copy_path) return null;
  const folder = code.copy_path.replace(/\/repository$/, "");
  const only = code.milestones.map((m) => `#${m.task}`).join(", ");
  if (code.made)
    return (
      <div className="mb-5 grid grid-cols-[minmax(0,1fr)] gap-2 text-[13px] text-fg-2">
        <p className="break-words">
          Orbit made the repository of this project, so its code is only in <Mono>{folder}</Mono>. It stays there until
          you delete that folder. To keep the code elsewhere, run this in a folder of yours:
        </p>
        <Command>{clone(code)}</Command>
        {only && (
          <p>
            The code of {only} is not in {code.branch}. The new folder has it too, on the branches{" "}
            {code.milestones.map((m) => `origin/${m.branch}`).join(", ")}.
          </p>
        )}
      </div>
    );
  return (
    <p className="mb-5 text-[13px] break-words text-fg-2">
      Orbit&apos;s copy of its code stays in <Mono>{folder}</Mono> until you delete that folder.
      {only && ` The code of ${only} is only there: merge it first if you need it.`}
    </p>
  );
}
