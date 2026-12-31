import type { ReactNode } from "react";
import { formatDateTime } from "../../shared/lib/format";
import { useNamedTasks } from "../tasks";
import { useOrbit } from "./api";
import { Command } from "./Command";
import type { OrbitCode, OrbitMilestone } from "./types";
import { quoted } from "./words";

/** The base branch as orbit last read it, and the finished milestones that are not in it. `fetch`: looks at it now. */
export function Code({ code, fetch }: { code: OrbitCode; fetch: ReactNode }) {
  const named = useNamedTasks(code.milestones.map((m) => `#${m.task}`));
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2.5 border-t border-line px-4 py-2.5 text-[13px] text-fg-2">
        <p className="min-w-0 break-words">
          Base branch <Mono>{code.branch}</Mono> at <Mono>{code.commit.slice(0, 7)}</Mono>
          {code.at > 0 && (
            <span className="text-muted">, read {formatDateTime(new Date(code.at * 1000).toISOString())}</span>
          )}
        </p>
        {fetch}
      </div>
      {code.milestones.length > 0 && (
        <section
          aria-label="Finished, not merged yet"
          className="grid gap-3 border-t border-line px-4 py-3 text-[13px]"
        >
          <div>
            <h3 className="font-semibold">Finished, not merged yet</h3>
            <p className="text-fg-2">
              {code.copy_path
                ? `This code is only in orbit's own copy until you merge it into ${code.branch}.`
                : "Ask an admin for its code."}
            </p>
          </div>
          <ul className="grid gap-3">
            {code.milestones.map((m) => (
              <li key={m.task} className="grid min-w-0 gap-2">
                <span className="min-w-0 break-words">{named(m.task)}</span>
                {code.copy_path && (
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
    </>
  );
}

const Mono = ({ children }: { children: string }) => (
  <code className="font-mono text-xs break-all text-fg">{children}</code>
);

/** The commands for a milestone, by its commit: a name can move. */
function Merging({ code, milestone }: { code: OrbitCode; milestone: OrbitMilestone }) {
  const { task, branch, commit, base, ci } = milestone;
  return (
    <div className="grid gap-2 text-fg-2">
      <p>In your own repository, get it and look at it:</p>
      <Command>
        {[
          `git fetch ${quoted(code.copy_path)} +refs/heads/${branch}:refs/remotes/orbit/m-${task}`,
          `git diff ${base.slice(0, 12)}...${commit.slice(0, 12)}`,
        ].join("\n")}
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

/** The commands for the code of a milestone, where it is spoken of elsewhere; `otherwise` when orbit does not know it
 * or this person may not have them. */
export function MilestoneCode({ project, task, otherwise }: { project: number; task: number; otherwise: ReactNode }) {
  const { data, isLoading } = useOrbit(project, { watched: false });
  const code = data?.code;
  const milestone = code?.milestones.find((m) => m.task === task);
  if (isLoading) return null;
  if (data?.away) return <p className="text-muted">The orbit service does not answer, so its code is not shown.</p>;
  if (!code) return otherwise;
  if (!milestone) return null;
  if (!code.copy_path) return <p className="text-muted">Ask an admin for its code.</p>;
  return <Merging code={code} milestone={milestone} />;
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
