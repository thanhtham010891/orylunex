import { Fragment } from "react";
import { Link } from "react-router";
import { formatDay, plural } from "../../shared/lib/format";
import { Collapsible } from "../../shared/ui/Collapsible";
import { Icon } from "../../shared/ui/Icon";
import { Markdown } from "../../shared/ui/Markdown";
import { allShown } from "./allShown";
import { byTask, counts, fieldLabel, fieldValue, finishes, taskKey, type TaskOfProposal, titlesOf } from "./describe";
import type { Change, PlanOutcome, ProjectOfProposals, ProposalDetail } from "./types";

type Titles = Map<string, string>;

/** What a proposal would change, task by task; before it, what would stop it, and what a plan comes to. */
export function ProposalChanges({ proposal, project }: { proposal: ProposalDetail; project?: ProjectOfProposals }) {
  const { changes, plan, problem, texts } = proposal;
  const titles = titlesOf(proposal, changes);
  const groups = byTask(changes);
  const total = counts(groups);
  return (
    <div className="grid gap-3 text-[13px]">
      {problem && (
        <p className="rounded-lg border border-warning/30 bg-warning-soft px-3 py-2 text-warning">
          It can no longer be done as proposed: {problem}
        </p>
      )}
      {total && <p className="font-medium">{total}</p>}
      {plan && <PlanSummary plan={plan} titles={titles} />}
      {changes.length > 0 && (
        // Never folded: every task is seen before it is agreed to. Only long descriptions are.
        <ul aria-label="What would change" className="divide-y divide-line rounded-lg border border-line">
          {groups.map((group) => (
            <li key={group.key} className="grid gap-1.5 px-3 py-2.5">
              {group.key === "team" ? (
                "The team of the project"
              ) : (
                <TaskChanges changes={group.changes} titles={titles} finished={finishes(group.changes, project)} />
              )}
            </li>
          ))}
        </ul>
      )}
      {texts.map((t) => (
        <div key={t.task} className="grid gap-2">
          <p className="text-warning">The description of #{t.task} changed since it was last agreed.</p>
          <BeforeAfter before={t.agreed} after={t.now} labels={["Description agreed", "Description now"]} />
        </div>
      ))}
    </div>
  );
}

function TaskName({ of, titles }: { of: TaskOfProposal; titles: Titles }) {
  const title = titles.get(taskKey(of));
  if (!of.task) return <>{title ?? "a new task"}</>;
  return (
    <Link to={`/tasks/${of.task}`} className="text-fg hover:text-primary">
      #{of.task} {title}
    </Link>
  );
}

function PlanSummary({ plan, titles }: { plan: PlanOutcome; titles: Titles }) {
  const undated = plan.without_due_date.length;
  return (
    <div className="grid gap-1 text-fg-2">
      <p>
        {[
          plan.last_due_date && `Ends ${formatDay(plan.last_due_date)}`,
          plan.working_days > 0 && `${plural(plan.working_days, "working day")} on the longest path`,
          undated > 0 && `${plural(undated, "task")} without a due date`,
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>
      {plan.critical_path.length > 1 && (
        <p>
          Longest path:{" "}
          {plan.critical_path.map((t, i) => (
            <span key={taskKey(t)}>
              {i > 0 && " → "}
              <TaskName of={t} titles={titles} />
            </span>
          ))}
        </p>
      )}
      {plan.conflicts > 0 && (
        <p className="text-warning">{plural(plan.conflicts, "date")} earlier than what the task waits for.</p>
      )}
    </div>
  );
}

/** All that happens to one task: a new one with its fields in one line, or each field with the value before and after. */
function TaskChanges({ changes, titles, finished }: { changes: Change[]; titles: Titles; finished: boolean }) {
  const [first] = changes;
  if (!first) return null;
  const made = changes.some((c) => c.act === "make");
  const fields = changes.flatMap((c) => c.fields).filter((f) => !(made && f.name === "title"));
  const short = fields.filter((f) => f.name !== "description");
  const has = (act: Change["act"]) => changes.some((c) => c.act === act);
  const blockers = (act: "link" | "unlink") =>
    changes.filter((c) => c.act === act).map((c) => ({ task: c.blocked_by, new: c.blocked_by_new }));
  return (
    <>
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1 font-medium break-words">
        {made && <span className="chip">New</span>}
        {first.milestone && (
          <span className="chip">
            <Icon name="diamond" className="size-3" />
            Milestone
          </span>
        )}
        <span className="min-w-0 break-words">
          <TaskName of={first} titles={titles} />
        </span>
      </p>
      {made && short.length > 0 && (
        <p className="text-fg-2">
          {short.map((f) => `${fieldLabel(f.name)}: ${fieldValue(f.name, f.after)}`).join(" · ")}
        </p>
      )}
      {!made &&
        short.map((f) => (
          <p key={f.name} className="break-words text-fg-2">
            {fieldLabel(f.name)}: <del>{fieldValue(f.name, f.before)}</del>
            <span aria-hidden="true"> → </span>
            <ins className="font-medium text-fg no-underline">{fieldValue(f.name, f.after)}</ins>
          </p>
        ))}
      {finished && first.milestone && first.task && (
        <p className="text-muted">
          If orylunex orbit works on it, its code is on the branch{" "}
          <code className="font-mono text-xs break-all">orylunex/m-{first.task}</code>: look at it, and merge it into
          your base branch with a merge commit.
        </p>
      )}
      {has("trash") && <p className="text-danger">Moves to the trash</p>}
      {has("attach") && <p className="text-fg-2">Gets a file</p>}
      <Blockers label="Waits for" of={blockers("link")} titles={titles} />
      <Blockers label="No longer waits for" of={blockers("unlink")} titles={titles} />
      {fields
        .filter((f) => f.name === "description")
        .map((f) =>
          made ? (
            <Collapsible key={f.name} compact counted>
              <Markdown text={f.after ?? ""} plugin={allShown} />
            </Collapsible>
          ) : (
            <BeforeAfter
              key={f.name}
              before={f.before ?? ""}
              after={f.after ?? ""}
              labels={["Description before", "Description after"]}
            />
          ),
        )}
    </>
  );
}

function Blockers({ label, of, titles }: { label: string; of: TaskOfProposal[]; titles: Titles }) {
  if (!of.length) return null;
  return (
    <p className="text-fg-2">
      {label}{" "}
      {of.map((blocker, i) => (
        <Fragment key={taskKey(blocker)}>
          {i > 0 && ", "}
          <TaskName of={blocker} titles={titles} />
        </Fragment>
      ))}
    </p>
  );
}

/** Two versions of a description, side by side where there is room. */
function BeforeAfter({ before, after, labels }: { before: string; after: string; labels: [string, string] }) {
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      {[before, after].map((text, i) => (
        <div key={labels[i]} className="min-w-0 rounded-lg border border-line bg-surface-2 px-3 py-2">
          <p className="mb-1 text-xs font-medium text-muted">{labels[i]}</p>
          <Collapsible compact counted>
            {text ? <Markdown text={text} plugin={allShown} /> : <p className="text-muted">Empty</p>}
          </Collapsible>
        </div>
      ))}
    </div>
  );
}
