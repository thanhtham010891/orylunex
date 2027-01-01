import { type ReactNode, useState } from "react";
import { Link } from "react-router";
import { describeError } from "../../shared/api/errors";
import { plural } from "../../shared/lib/format";
import { scoped } from "../../shared/lib/projectParam";
import { formatWhen } from "../../shared/lib/when";
import { useNamedTasks } from "../tasks";
import { useOrbit, useOrbitCommand } from "./api";
import { Command } from "./Command";
import { clone, whyHeld } from "./codeWords";
import type { OrbitCode, OrbitMilestone } from "./types";
import { quoted } from "./words";

/** The base branch as orbit last read it, and the finished milestones that are not in it. `fetch`: looks at it now. */
export function Code({ project, code, fetch }: { project: number; code: OrbitCode; fetch: ReactNode }) {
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
          className="grid grid-cols-[minmax(0,1fr)] gap-3 border-t border-line px-5 py-4 max-sm:px-4"
        >
          <div>
            <h3 className="font-semibold">Finished, not merged yet</h3>
            <p className="text-fg-2">
              {code.made
                ? `Orbit merges what is approved into ${code.branch} while it runs.`
                : code.copy_path
                  ? `This code is only in orbit's own copy until you merge it into ${code.branch}.`
                  : "Ask an admin for its code."}
            </p>
          </div>
          <ul className="grid grid-cols-[minmax(0,1fr)] gap-3">
            {code.milestones.map((m) => (
              <li key={m.task} className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-2">
                <span className="min-w-0 break-words">{named(m.task)}</span>
                {code.made && m.held && <p className="[overflow-wrap:anywhere] text-fg-2">{whyHeld(code, m)}</p>}
                {m.held === "asked" && !!code.copy_path && <AnswerIt project={project} />}
                {code.copy_path && (!code.made || byHand(m)) && (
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

export const Mono = ({ children }: { children: string }) => (
  <code className="font-mono text-xs break-all text-fg">{children}</code>
);

/** The commands for a milestone, by its commit: a name can move. */
function Merging({ code, milestone }: { code: OrbitCode; milestone: OrbitMilestone }) {
  const { task, branch, commit, base, ci, held, of } = milestone;
  if (code.made)
    return (
      <div className="grid grid-cols-[minmax(0,1fr)] gap-2 text-fg-2">
        <p>
          Get the code, and merge it
          {of.length > 0 && `, which brings in the work of ${of.map((m) => `#${m}`).join(", ")} too`}:
        </p>
        <Command>{`${clone(code, code.branch, `merge-${task}`)} && git merge origin/${branch}`}</Command>
        {held === "conflict" && <p>Correct the files that git names, and commit them.</p>}
        <p>Then give the code back:</p>
        <Command>{`git push origin ${quoted(code.branch)}`}</Command>
      </div>
    );
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-2 text-fg-2">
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

const byHand = ({ held }: OrbitMilestone) => !!held && held !== "asked";

const AnswerIt = ({ project }: { project: number }) => (
  <Link className="w-fit font-medium text-primary hover:underline" to={scoped("/waiting", project)}>
    Answer it
  </Link>
);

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
  if (code.made && !(byHand(milestone) && code.copy_path))
    return (
      <p className="[overflow-wrap:anywhere] text-fg-2">
        {whyHeld(code, milestone) || `Once it is approved, orbit merges its code into ${code.branch} while it runs.`}
      </p>
    );
  if (!code.copy_path) return <p className="text-muted">Ask an admin for its code.</p>;
  const works = data.doing === "running" || data.doing === "waiting";
  const looking = command.isPending || (asked === code.at && !data.unread.since);
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-2">
      {!code.made && (
        <p className="text-fg-2">
          Approve says that the milestone is done. It changes nothing in your repository: you merge the code yourself,
          before or after.
        </p>
      )}
      {code.made && <p className="[overflow-wrap:anywhere] text-fg-2">{whyHeld(code, milestone)}</p>}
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
