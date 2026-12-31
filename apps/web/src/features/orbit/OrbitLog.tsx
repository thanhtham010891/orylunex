import { useCallback, useLayoutEffect, useRef, useState } from "react";
import { blockingError } from "../../shared/api/refresh";
import { CopyButton } from "../../shared/ui/CopyButton";
import { QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { useSectionTab } from "../../shared/ui/sectionTab";
import { useNamedTasks } from "../tasks";
import { LogLines } from "./LogLines";
import { asText, nameOf } from "./logText";
import type { LogRun } from "./types";
import { type LogFilter, useLogLines, useLogRuns, useShownLines } from "./useOrbitLog";

/** What the team did, line by line, for admins: one run at a time, all of it, one task or only the errors. */
export function OrbitLog({ project, on }: { project: number; on: boolean }) {
  const shown = useSectionTab()?.active ?? true;
  const [chosen, setChosen] = useState(""); // empty: the newest
  const [filter, setFilter] = useState<LogFilter>({ errors: false });
  // Not there while another tab is: it asks for nothing then, and begins at the newest run again.
  return shown ? (
    <Log project={project} on={on} chosen={chosen} onChoose={setChosen} filter={filter} onFilter={setFilter} />
  ) : null;
}

interface LogProps {
  project: number;
  on: boolean;
  chosen: string;
  onChoose: (run: string) => void;
  filter: LogFilter;
  onFilter: (filter: LogFilter) => void;
}

function Log({ project, on, chosen, onChoose, ...filtered }: LogProps) {
  const { data: runs, error, isFetchedAfterMount } = useLogRuns(project, on);
  const [opened, setOpened] = useState(""); // the newest when the log was opened: a later one takes nobody's place
  const newest = runs?.[0];
  if (newest && isFetchedAfterMount && !opened) setOpened(newest.id);
  if (blockingError(error, runs)) return <QueryError error={error} what="Log" />;
  if (!runs) return <SkeletonList count={3} />;
  if (!newest)
    return <p className="px-4 py-3.5 text-[13px] text-muted">Nothing yet. It begins with the first start.</p>;
  const find = (id: string) => runs.find((r) => r.id === id);
  const run = find(chosen) ?? find(opened) ?? newest;
  const choose = (id: string) => {
    onChoose(id === newest.id ? "" : id);
    setOpened(newest.id);
  };
  return (
    <Run
      {...filtered}
      project={project}
      on={on}
      run={run}
      runs={runs}
      onRun={choose}
      later={!find(chosen) && run !== newest}
    />
  );
}

interface RunProps extends Pick<LogProps, "project" | "on" | "filter" | "onFilter"> {
  run: LogRun;
  runs: LogRun[];
  onRun: (id: string) => void;
  /** Another run began since this one was opened. */
  later: boolean;
}

function Run({ project, on, run, runs, onRun, later, filter, onFilter }: RunProps) {
  const part = { project, run: run.id, filter };
  const following = useRef(true);
  const [goTo, setGoTo] = useState<number | null>(null); // the line a task was chosen by
  const lines = useLogLines(part, { on, newest: run === runs[0], following });
  const named = useNamedTasks(filter.task === undefined ? [] : [`#${filter.task}`]);
  const now = useShownLines(part);
  const copied = useCallback(() => asText(run, now()?.lines ?? []), [run, now]);
  const page = lines.data;

  const change = (next: LogFilter, place: number | null = null) => {
    setGoTo(place);
    onFilter(next);
  };
  const latest = useRef(change);
  useLayoutEffect(() => {
    latest.current = change;
  });
  // All of the task, also from Errors only: what led to an error is not an error.
  const onTask = useCallback((task: number, place: number) => latest.current({ task, errors: false }, place), []);

  return (
    <>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line px-4 py-2.5 text-[13px]">
        <select
          aria-label="Run"
          className="input w-auto max-w-full"
          value={run.id}
          onChange={(event) => {
            setGoTo(null);
            onRun(event.target.value);
          }}
        >
          {runs.map((r) => (
            <option key={r.id} value={r.id}>
              {nameOf(r)}
            </option>
          ))}
        </select>
        <label className="flex cursor-pointer items-center gap-2">
          <input
            type="checkbox"
            checked={filter.errors}
            onChange={(event) => change({ ...filter, errors: event.target.checked })}
          />
          Errors only
        </label>
        {!!page?.lines.length && (
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <CopyButton text={copied} />
          </div>
        )}
        {filter.task !== undefined && (
          <p className="flex min-w-0 basis-full flex-wrap items-center gap-2">
            <span className="min-w-0 break-words">Only {named(filter.task)}</span>
            <button type="button" className="btn btn-sm" onClick={() => change({ errors: filter.errors }, -1)}>
              Show all tasks
            </button>
          </p>
        )}
        {later && (
          <p role="status" className="flex basis-full flex-wrap items-center gap-2">
            Orbit started again.
            <button type="button" className="btn btn-sm" onClick={() => onRun(runs[0]?.id ?? "")}>
              Show the new run
            </button>
          </p>
        )}
      </div>
      {blockingError(lines.error, page) ? (
        <QueryError error={lines.error} what="Log" />
      ) : !page ? (
        <SkeletonList count={3} />
      ) : (
        <LogLines
          // Another run or filter begins at its end again.
          key={`${run.id} ${filter.task} ${filter.errors}`}
          part={part}
          run={run}
          page={page}
          goTo={goTo}
          following={following}
          onTask={onTask}
        />
      )}
    </>
  );
}
