import { type ReactNode, useState } from "react";
import { describeError } from "../../shared/api/errors";
import { plural } from "../../shared/lib/format";
import { formatWhen } from "../../shared/lib/when";
import { useNamedTasks } from "../tasks";
import { useOrbit, useOrbitCommand } from "./api";
import { Command } from "./Command";
import type { OrbitCode, OrbitMilestone } from "./types";
import { quoted } from "./words";

/** The base branch as orbit last read it, and the finished milestones that are not in it. `fetch`: looks at it now. */
export function Code({ code, fetch }: { code: OrbitCode; fetch: ReactNode }) {
  const named = useNamedTasks(code.milestones.map((m) => `#${m.task}`));
  const merged = code.merged.length;
  return (
    <section aria-labelledby="code" className="card overflow-hidden text-[13px]">
      <div className="px-5 py-4 max-sm:px-4">
        <div className="flex flex-wrap items-center justify-between gap-2.5 text-muted">
          <p className="min-w-0 break-words">
            <span id="code" role="heading" aria-level={2} className="mr-2.5 text-sm font-semibold text-fg">
              Code
            </span>
            {merged > 0 && `${plural(merged, "milestone")} ${merged === 1 ? "is" : "are"} in ${code.branch}. `}
            <Mono>{code.branch}</Mono> is at <Mono>{code.commit.slice(0, 7)}</Mono>
            {code.at > 0 && `, read ${formatWhen(new Date(code.at * 1000).toISOString())}`}
          </p>
          {fetch}
        </div>
        {code.made && code.copy_path && (
          <details className="mt-2">
            <summary className="w-fit cursor-pointer font-medium text-fg-2 hover:text-fg">Get the code</summary>
            <div className="mt-2 grid gap-2 text-fg-2">
              <p>Orbit made this repository. To get the code, run this in a folder of yours:</p>
              <Command>{clone(code)}</Command>
            </div>
          </details>
        )}
      </div>
      {code.milestones.length > 0 && (
        <section
          aria-label="Finished, not merged yet"
          className="grid gap-3 border-t border-line px-5 py-4 max-sm:px-4"
        >
          <div>
            <h3 className="font-semibold">Finished, not merged yet</h3>
            <p className="text-fg-2">
              {code.made
                ? `Once it is approved, orbit merges it into ${code.branch} while it runs.`
                : code.copy_path
                  ? `This code is only in orbit's own copy until you merge it into ${code.branch}.`
                  : "Ask an admin for its code."}
            </p>
          </div>
          <ul className="grid gap-3">
            {code.milestones.map((m) => (
              <li key={m.task} className="grid min-w-0 gap-2">
                <span className="min-w-0 break-words">{named(m.task)}</span>
                {m.in_conflict && !code.copy_path && <Blocked />}
                {code.copy_path && (!code.made || m.in_conflict) && (
                  <details open={code.milestones.length === 1}>
                    <summary className="mb-2 w-fit cursor-pointer font-medium text-primary">How to merge it</summary>
                    <Merging code={code} milestone={m} />
                  </details>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
    </section>
  );
}

const Mono = ({ children }: { children: string }) => (
  <code className="font-mono text-xs break-all text-fg">{children}</code>
);

/** A new folder with the code. Each part only after the one before: the folder may be there, with older code. */
const clone = ({ copy_path, branch }: OrbitCode, of = branch, folder = "orbit-code") =>
  `git clone --branch ${quoted(of)} ${quoted(copy_path)} ${folder} && cd ${folder}`;

/** The commands for a milestone, by its commit: a name can move. */
function Merging({ code, milestone }: { code: OrbitCode; milestone: OrbitMilestone }) {
  const { task, branch, commit, base, ci, conflicts } = milestone;
  if (code.made)
    return (
      <div className="grid gap-2 text-fg-2">
        <p className="break-words">
          Orbit could not merge it into {code.branch}: both changed {conflicts.join(", ")}. Get the code, and merge it:
        </p>
        <Command>{`${clone(code, code.branch, `merge-${task}`)} && git merge origin/${branch}`}</Command>
        <p>Correct the files that git names, commit them, and give the code back:</p>
        <Command>{`git push origin ${quoted(code.branch)}`}</Command>
      </div>
    );
  return (
    <div className="grid gap-2 text-fg-2">
      <p>Get it into your repository, and look at it:</p>
      <Command>
        {[
          `cd ${quoted(code.repository)}`,
          `git fetch ${quoted(code.copy_path)} +refs/heads/${branch}:refs/remotes/orbit/m-${task}`,
          `git diff ${base.slice(0, 12)}...${commit.slice(0, 12)}`,
        ].join(" &&\n")}
      </Command>
      <p>Then merge it:</p>
      <Command>{`git switch ${quoted(code.branch)} && git merge ${commit.slice(0, 12)}`}</Command>
      {ci.length > 0 && (
        <p className="break-words text-warning">
          It changes what your CI runs, so look at these files before you push: {ci.join(", ")}
        </p>
      )}
    </div>
  );
}

/** For who may not see the commands. */
const Blocked = () => <p className="text-muted">Orbit could not merge it. An admin sees how to.</p>;

/** The commands for the code of a milestone, where it is spoken of elsewhere; nothing when orbit does not know
 * it. */
export function MilestoneCode({ project, task }: { project: number; task: number }) {
  const [asked, setAsked] = useState<number>(); // when the base branch had been read, as it was pressed
  const { data, isLoading } = useOrbit(project, {
    watched: (orbit) => (asked !== undefined && asked === orbit?.code?.at && !orbit.unread.since ? true : "slowly"),
  });
  const command = useOrbitCommand(project);
  const code = data?.code;
  const milestone = code?.milestones.find((m) => m.task === task);
  if (isLoading) return null;
  if (data?.away) return <p className="text-muted">The orbit service does not answer, so its code is not shown.</p>;
  if (code?.merged.includes(task)) return <p className="font-medium text-success">Merged into {code.branch}.</p>;
  if (!code || !milestone) return null;
  if (code.made && !milestone.in_conflict)
    return <p className="text-fg-2">Once it is approved, orbit merges its code into {code.branch} while it runs.</p>;
  if (code.made && !code.copy_path) return <Blocked />;
  if (!code.copy_path) return <p className="text-muted">Ask an admin for its code.</p>;
  const works = data.doing === "running" || data.doing === "waiting";
  const looking = command.isPending || (asked === code.at && !data.unread.since);
  return (
    <div className="grid gap-2">
      {!code.made && (
        <p className="text-fg-2">
          Approve says that the milestone is done. It changes nothing in your repository: you merge the code yourself,
          before or after.
        </p>
      )}
      <Merging code={code} milestone={milestone} />
      {!works && <p className="text-muted">Start orbit to have it look whether the code is merged.</p>}
      {works && (
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            className="btn btn-sm"
            disabled={looking}
            onClick={() => {
              setAsked(code.at);
              command.mutate({ name: "fetch" }, { onError: () => setAsked(undefined) });
            }}
          >
            {looking ? "Looking…" : "I merged it"}
          </button>
          <span role="status" className="text-muted">
            {asked !== undefined &&
              !looking &&
              (data.unread.since ? "The repository cannot be read now." : `It is not in ${code.branch} yet.`)}
          </span>
          {command.error && <span className="text-danger">Could not look. {describeError(command.error)}</span>}
        </div>
      )}
    </div>
  );
}

/** Under what an agent asks about a task: how to get its code, for an admin. */
export function TaskCode({ project, task }: { project: number; task: number }) {
  const code = useOrbit(project, { watched: false }).data?.code;
  if (!code?.copy_path || !code.tasks.includes(task)) return null;
  return (
    <details className="mb-2 text-[13px]">
      <summary className="w-fit cursor-pointer font-medium text-primary">See the code of this task</summary>
      <div className="mt-2 grid gap-2 text-fg-2">
        <p>In a terminal on the machine of Orylunex, this makes a folder with the code as the team left it:</p>
        <Command>{clone(code, `orylunex/task-${task}`, `task-${task}`)}</Command>
      </div>
    </details>
  );
}

/** For who deletes a project: what orbit leaves on the machine, and what is nowhere else. */
export function LeftBehind({ project }: { project: number }) {
  const code = useOrbit(project, { watched: false }).data?.code;
  if (!code?.copy_path) return null;
  const only = code.milestones.map((m) => `#${m.task}`).join(", ");
  return (
    <p className="mb-5 text-[13px] break-words text-fg-2">
      Orbit&apos;s copy of its code stays in <Mono>{code.copy_path.replace(/\/repository$/, "")}</Mono> until you delete
      that folder.
      {only && ` The code of ${only} is only there: merge it first if you need it.`}
    </p>
  );
}
