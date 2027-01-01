import { type ReactNode, useCallback, useRef, useState } from "react";
import { blockingError } from "../../shared/api/refresh";
import { CopyButton } from "../../shared/ui/CopyButton";
import { QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { useNamedTasks } from "../tasks";
import { LogLines } from "./LogLines";
import { asText, nameOf } from "./logText";
import type { LogRun } from "./types";
import { type LogFilter, useLogLines, useLogRuns, useShownLines } from "./useOrbitLog";

/** What the team did, for admins: one run at a time, all of it, one task or only the errors. */
export function OrbitLog({ project, on }: { project: number; on: boolean }) {
  const [chosen, setChosen] = useState(""); // empty: the newest
  const [filter, setFilter] = useState<LogFilter>({ errors: false });
  const { data: runs, error, isFetchedAfterMount } = useLogRuns(project, on);
  const [opened, setOpened] = useState(""); // the newest when the log was opened: a later one takes nobody's place
  const newest = runs?.[0];
  if (newest && isFetchedAfterMount && !opened) setOpened(newest.id);
  if (blockingError(error, runs)) return <QueryError error={error} what="Log" />;
  if (!runs) return <SkeletonList count={3} />;
  if (!newest)
    return (
      <>
        <Title />
        <p className="text-[13px] text-muted">Nothing yet. It begins with the first start.</p>
      </>
    );
  const find = (id: string) => runs.find((r) => r.id === id);
  const run = find(chosen) ?? find(opened) ?? newest;
  const choose = (id: string) => {
    setChosen(id === newest.id ? "" : id);
    setOpened(newest.id);
  };
  return (
    <Run
      filter={filter}
      onFilter={setFilter}
      project={project}
      on={on}
      run={run}
      runs={runs}
      onRun={choose}
      later={!find(chosen) && run !== newest}
    />
  );
}

const Title = ({ children }: { children?: ReactNode }) => (
  <div className="mb-3 flex flex-wrap items-center justify-between gap-2.5">
    <h2 id="log-heading" className="text-lg font-semibold tracking-tight">
      Log
    </h2>
    {children}
  </div>
);

interface RunProps {
  project: number;
  on: boolean;
  filter: LogFilter;
  onFilter: (filter: LogFilter) => void;
  run: LogRun;
  runs: LogRun[];
  onRun: (id: string) => void;
  /** Another run began since this one was opened. */
  later: boolean;
}

function Run({ project, on, run, runs, onRun, later, filter, onFilter }: RunProps) {
  const part = { project, run: run.id, filter };
  const following = useRef(true);
  const lines = useLogLines(part, { on, newest: run === runs[0], following });
  const named = useNamedTasks(filter.task === undefined ? [] : [`#${filter.task}`]);
  const now = useShownLines(part);
  const copied = useCallback(() => asText(run, now()?.lines ?? []), [run, now]);
  const page = lines.data;

  return (
    <>
      <Title>
        <div className="ml-auto flex max-w-full flex-wrap items-center gap-2">
          {!!page?.lines.length && <CopyButton text={copied} />}
          <button
            type="button"
            className="btn btn-sm aria-pressed:border-primary aria-pressed:bg-primary-soft aria-pressed:text-primary"
            aria-pressed={filter.errors}
            onClick={() => onFilter({ ...filter, errors: !filter.errors })}
          >
            Errors only
          </button>
          <select
            aria-label="Run"
            className="input h-7 w-auto max-w-full py-0 text-xs"
            value={run.id}
            onChange={(event) => onRun(event.target.value)}
          >
            {runs.map((r) => (
              <option key={r.id} value={r.id}>
                {nameOf(r)}
              </option>
            ))}
          </select>
        </div>
      </Title>
      {filter.task !== undefined && (
        <p className="mb-3 flex min-w-0 flex-wrap items-center gap-2 text-[13px]">
          <span className="min-w-0 break-words">Only {named(filter.task)}</span>
          <button type="button" className="btn btn-sm" onClick={() => onFilter({ errors: filter.errors })}>
            Show all tasks
          </button>
        </p>
      )}
      {later && (
        <p role="status" className="mb-3 flex flex-wrap items-center gap-2 text-[13px]">
          Orbit started again.
          <button type="button" className="btn btn-sm" onClick={() => onRun(runs[0]?.id ?? "")}>
            Show the new run
          </button>
        </p>
      )}
      {blockingError(lines.error, page) ? (
        <QueryError error={lines.error} what="Log" />
      ) : !page ? (
        <SkeletonList count={3} />
      ) : (
        <LogLines
          key={`${run.id} ${filter.task} ${filter.errors}`}
          part={part}
          run={run}
          page={page}
          live={on && run === runs[0]}
          following={following}
          // All of the task: what led to an error is not an error.
          onTask={(task) => onFilter({ task, errors: false })}
        />
      )}
    </>
  );
}
