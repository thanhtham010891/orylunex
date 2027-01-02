import { Children, type ReactNode, useState } from "react";
import { Link } from "react-router";
import { describeError } from "../../shared/api/errors";
import { LIMITS } from "../../shared/api/limits";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { Section } from "../../shared/ui/Section";
import { Icon } from "../../shared/ui/Icon";
import { useActionToast } from "../../shared/ui/Toast";
import { wikiHref } from "../../shared/lib/wikiHref";
import {
  formatDayTime,
  isOpen,
  isRun,
  type MentionedPage,
  type Task,
  TaskLinkRow,
  type TaskSummary,
  useTaskMentions,
} from "../tasks";
import { useDependencies, useDependencyMutations } from "./api";
import { TaskPicker } from "./TaskPicker";

/** This task should begin after its unfinished blocker ends (same rule as the timeline warnings of the API):
 * without times a task begins at the start of its day and ends at the end of its due day. */
function scheduleWarning(task: Task, blocker: TaskSummary): string | undefined {
  const begins = task.start_date ?? task.due;
  if (!isOpen(task) || !isOpen(blocker) || !blocker.due || !begins) return undefined;
  const beginsAt = `${begins}T${(task.start_date && task.start_time) || "00:00"}`;
  const endsAt = blocker.due_time ? `${blocker.due}T${blocker.due_time}` : `${blocker.due}T24:00`;
  if (beginsAt >= endsAt) return undefined;
  const starts = formatDayTime(begins, task.start_date ? task.start_time : null);
  return `This task starts ${starts}, but "${blocker.title}" is only due ${formatDayTime(blocker.due, blocker.due_time)}.`;
}

/** A page of a wiki that mentions the task, or that it mentions. */
function PageRow({ page }: { page: MentionedPage }) {
  const text = "min-w-0 flex-1 truncate text-[13px]";
  return (
    <li className="flex min-h-8 items-center gap-2 rounded-md px-2 hover:bg-surface-2">
      <Icon name="book" className="size-4 shrink-0 text-muted" />
      {page.in_trash || page.project_id === null ? (
        <span className={`${text} text-muted`}>{page.title} (in trash)</span>
      ) : (
        <Link to={wikiHref(page.project_id, page.id)} className={`${text} hover:text-primary`}>
          {page.title}
        </Link>
      )}
      <span className="font-mono text-xs text-muted tabular-nums">#{page.id}</span>
      <span aria-hidden="true" className="size-6" />
    </li>
  );
}

/** How many tasks the server lists as blocked by a task, and as mentioning it: the newest ones. */
const LISTED = 50;

/** A group of the Links tab: a heading, its tasks, and what follows them (the picker, a note). */
function Group({ title, children, more }: { title: string; children: ReactNode; more?: ReactNode }) {
  return (
    <div>
      <h3 className="eyebrow mb-1 px-2">{title}</h3>
      {/* Not while the picker opens on no blocker: an empty list would still be announced. */}
      {Children.count(children) > 0 && (
        <ul aria-label={title} className="flex flex-col">
          {children}
        </ul>
      )}
      {more}
    </div>
  );
}

const newest = (count: number) =>
  count >= LISTED && <p className="mt-1 px-2 text-xs text-muted">The newest {LISTED}; older ones are not listed.</p>;

/**
 * The Links tab of a task: the tasks it is blocked by and those it blocks,
 * then the tasks and pages that mention it and those it mentions. A group with no task is
 * left out. A run of a schedule has no dependencies, so only its mentions.
 */
export function LinksPanel({ task }: { task: Task }) {
  const run = isRun(task);
  const dependencies = useDependencies(task.id, !run);
  const mentions = useTaskMentions(task.id);
  const m = useDependencyMutations(task.id);
  const { toast, fail } = useActionToast();
  const [picking, setPicking] = useState(false);
  const [error, setError] = useState("");
  const [pendingRemove, setPendingRemove] = useState<TaskSummary | null>(null);

  const blockedBy = dependencies.data?.blocked_by ?? [];
  const blocking = dependencies.data?.blocking ?? [];
  const mentioned = mentions.data?.mentions ?? [];
  const mentionedIn = mentions.data?.mentioned_in ?? [];
  const pages = mentions.data?.pages ?? [];
  const inPages = mentions.data?.pages_mentioned_in ?? [];
  const total = [blockedBy, blocking, mentioned, mentionedIn, pages, inPages].reduce((n, list) => n + list.length, 0);
  // Blocking and Mentioned in list the newest LISTED only: then there may be more.
  const capped = [blocking, mentionedIn, inPages].some((list) => list.length >= LISTED);
  const open = blockedBy.filter((t) => isOpen(t)).length;
  const full = blockedBy.length >= LIMITS.blockersPerTask;
  const exclude = new Set([task.id, ...blockedBy.map((t) => t.id)]);

  async function pick(blocker: Task) {
    setError("");
    try {
      await m.add.mutateAsync(blocker.id);
      toast(`Now blocked by "${blocker.title}"`);
      setPicking(false);
    } catch (err) {
      setError(describeError(err));
    }
  }

  return (
    <Section
      id="links-heading"
      icon="link"
      title="Links"
      count={total ? `${total}${capped ? "+" : ""}` : undefined}
      actions={
        !run &&
        !picking && (
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            disabled={full}
            title={full ? `At most ${LIMITS.blockersPerTask} blockers` : undefined}
            onClick={() => {
              setError("");
              setPicking(true);
            }}
          >
            <Icon name="plus" className="size-3.5" />
            Add blocker
          </button>
        )
      }
    >
      {dependencies.isLoading || mentions.isLoading ? (
        <div className="skeleton h-10" />
      ) : dependencies.isError || mentions.isError ? (
        <p role="alert" className="px-2 text-[13px] text-danger">
          The links could not be loaded. Reload the page to try again.
        </p>
      ) : (
        <div className="flex flex-col gap-3">
          {isOpen(task) && open > 0 && (
            <p className="flex items-center gap-2 rounded-lg border border-warning/30 bg-warning-soft px-3 py-2 text-[13px] text-warning">
              <Icon name="lock" className="size-4" />
              Blocked: {open} unfinished task{open === 1 ? "" : "s"} must be done first.
            </p>
          )}
          {(blockedBy.length > 0 || picking) && (
            <Group
              title="Blocked by"
              more={
                picking && (
                  <TaskPicker
                    exclude={exclude}
                    busy={m.add.isPending}
                    error={error}
                    onPick={(t) => void pick(t)}
                    onClose={() => setPicking(false)}
                  />
                )
              }
            >
              {blockedBy.map((t) => (
                <TaskLinkRow
                  key={t.id}
                  task={t}
                  alert
                  warning={scheduleWarning(task, t)}
                  onRemove={() => setPendingRemove(t)}
                  removeLabel={`Remove blocker "${t.title}"`}
                />
              ))}
            </Group>
          )}
          {blocking.length > 0 && (
            <Group title="Blocking" more={newest(blocking.length)}>
              {blocking.map((t) => (
                <TaskLinkRow key={t.id} task={t} />
              ))}
            </Group>
          )}
          {mentionedIn.length + inPages.length > 0 && (
            <Group title="Mentioned in" more={newest(Math.max(mentionedIn.length, inPages.length))}>
              {mentionedIn.map((t) => (
                <TaskLinkRow key={t.id} task={t} />
              ))}
              {inPages.map((p) => (
                <PageRow key={p.id} page={p} />
              ))}
            </Group>
          )}
          {mentioned.length + pages.length > 0 && (
            <Group title="Mentions">
              {mentioned.map((t) => (
                <TaskLinkRow key={t.id} task={t} />
              ))}
              {pages.map((p) => (
                <PageRow key={p.id} page={p} />
              ))}
            </Group>
          )}
          {total === 0 && !picking && (
            <p className="px-2 text-[13px] text-muted">
              No links yet. {run ? "" : "Add a task that must be finished first, or "}
              {run ? "Write" : "write"} #{task.id} in another task&apos;s description to mention this one.
            </p>
          )}
        </div>
      )}
      <ConfirmDialog
        open={pendingRemove !== null}
        title="Remove blocker?"
        message={`"${task.title}" will no longer wait for "${pendingRemove?.title ?? ""}".`}
        confirmText="Remove"
        busy={m.remove.isPending}
        onCancel={() => setPendingRemove(null)}
        onConfirm={() => {
          const target = pendingRemove;
          setPendingRemove(null);
          if (target)
            m.remove.mutate(target.id, { onSuccess: () => toast(`Removed blocker "${target.title}"`), onError: fail });
        }}
      />
    </Section>
  );
}
