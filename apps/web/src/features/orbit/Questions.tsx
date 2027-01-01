import { useMemo, useState } from "react";
import { describeError } from "../../shared/api/errors";
import { blockingError } from "../../shared/api/refresh";
import { visible } from "../../shared/lib/allShown";
import { focusIfLost } from "../../shared/lib/focus";
import { formatDateTime, plural } from "../../shared/lib/format";
import { useKept } from "../../shared/lib/useKept";
import { DiffLines } from "../../shared/ui/BeforeAfter";
import { Collapsible } from "../../shared/ui/Collapsible";
import { QueryError } from "../../shared/ui/Feedback";
import type { InboxSource } from "../../shared/ui/Inbox";
import { useNamedTasks } from "../tasks";
import { useAnswerOrbit, useOrbitQuestion, useOrbitQuestions } from "./api";
import { Command } from "./Command";
import { diffRows } from "./diffRows";
import type { OrbitQuestion, OrbitQuestionDetail } from "./types";

/** The two answers, and what the second one leads to, by what is asked. */
interface Kind {
  yes: string;
  no: string;
  then: string;
}
const BRANCH: Kind = {
  yes: "Allow",
  no: "Refuse",
  then: "If you refuse, the tasks that need this branch stop. Put the branch right first, then comment on each of them.",
};
const FILE: Kind = {
  yes: "Allow",
  no: "Refuse",
  then: "If you refuse, it is not used and the task stops. Comment on the task or give it to a teammate again, and it goes on without it.",
};
const LASTING = "If you refuse, each task that meets this file stops until the file is changed in the repository.";
const KINDS: Record<string, Kind> = {
  base: {
    yes: "Allow",
    no: "Refuse",
    then: "If you refuse, the team goes on without them. You are asked again about newer ones, or after Fetch now on the Orbit page.",
  },
  in: {
    yes: "Yes, it is",
    no: "No",
    then: "With No, the team keeps the work of the milestone. You are asked again when one of the two branches changes.",
  },
  later: {
    yes: "Allow",
    no: "Refuse",
    then: "If you refuse, the task is not merged. It goes back, and the work of the later milestone has to come out of its branch.",
  },
  merge: {
    yes: "Merge it",
    no: "Refuse",
    then: "If you refuse, it is not merged. You are asked again when it changes, or after Fetch now on the Orbit page.",
  },
  tip: BRANCH,
  lost: BRANCH,
  branch: BRANCH,
};

/** On Waiting for you, for admins: what orbit asks about a project, and what it asked since the page was opened. */
export function useOrbitItems(project: number | "none", admin: boolean): InboxSource {
  const { data, error, isLoading } = useOrbitQuestions(project, admin);
  return {
    what: "The questions of orbit",
    isLoading,
    error: blockingError(error, data),
    items: useKept(data).map(({ item, gone }) => ({
      key: `orbit-${item.id}`,
      kind: "Orbit",
      at: item.asked_at,
      title: visible(item.title),
      gone,
      pane: <QuestionPane question={item} gone={gone} />,
    })),
  };
}

function QuestionPane({ question, gone }: { question: OrbitQuestion; gone: boolean }) {
  const { data: now, error } = useOrbitQuestion(question.id, true, gone);
  // Its text goes once it is answered: what was shown stays, or the page would move.
  const [shown, setShown] = useState<OrbitQuestionDetail>();
  if (now && now !== shown && now.state === "open") setShown(now);
  const named = useNamedTasks(question.tasks.map((id) => `#${id}`));
  const labelId = `orbit-question-${question.id}`;
  return (
    <article className="min-w-0" aria-labelledby={labelId}>
      <p className="text-[13px] text-muted">Orbit asks an admin, {formatDateTime(question.asked_at)}</p>
      <h2 id={labelId} className="mt-1 mb-3.5 text-lg leading-snug font-semibold tracking-tight break-words">
        {visible(question.title)}
      </h2>
      {question.tasks.length > 0 && (
        <p className="mb-3 flex flex-wrap items-baseline gap-x-2 gap-y-1 text-[13px] text-fg-2">
          {question.tasks.length === 1 ? "This task waits for it:" : "These tasks wait for it:"}
          {question.tasks.map((id) => (
            <span key={id} className="min-w-0 break-words">
              {named(id)}
            </span>
          ))}
        </p>
      )}
      {blockingError(error, now) ? (
        <QueryError error={error} what="The question" compact />
      ) : shown ? (
        <About about={shown} />
      ) : (
        !gone && (
          <div role="status">
            <span className="sr-only">Loading what it is about</span>
            <div className="skeleton" />
          </div>
        )
      )}
      <Answer question={question} labelId={labelId} gone={gone} now={now} ready={!!shown && !error} />
    </article>
  );
}

/** What is allowed or refused: nothing in it goes unseen, and what is left out is said. */
function About({ about }: { about: OrbitQuestionDetail }) {
  const { kind, commits, files, shown, is_diff, whole, command, more_commits, more_files } = about;
  const rows = useMemo(
    () => (is_diff ? diffRows(shown) : shown.split("\n").map((text) => ({ kind: "same" as const, text, count: 1 }))),
    [shown, is_diff],
  );
  return (
    <div className="grid min-w-0 gap-2 text-[13px]">
      {!whole && (
        <div className="grid min-w-0 gap-2 rounded-lg border border-warning/30 bg-warning-soft px-3 py-2">
          <p className="text-warning">
            <span className="font-semibold">Not shown whole.</span>
            {command && " On the machine of Orylunex, this shows all that changes:"}
          </p>
          {command && <Command>{visible(command)}</Command>}
        </div>
      )}
      <Names what="commit" names={commits} more={more_commits} />
      {(files.length > 1 || !shown) && <Names what="file" names={files} more={more_files} />}
      {shown && (
        <div className="min-w-0 font-mono text-xs">
          <DiffLines
            rows={rows}
            replaced={false}
            title={
              kind === "in"
                ? "How the base branch (+) differs from the milestone (−)"
                : is_diff
                  ? "What changes"
                  : "What it says"
            }
          />
        </div>
      )}
    </div>
  );
}

/** `more`: how many are not named. */
function Names({ what, names, more }: { what: string; names: string[]; more: number }) {
  if (!names.length) return null;
  return (
    <div className="min-w-0 rounded-lg border border-line bg-surface-2 px-3 py-2">
      <p className="mb-1 text-xs font-medium text-muted">{plural(names.length + more, what)}</p>
      <Collapsible compact counted>
        <ul className="grid gap-0.5 font-mono text-xs">
          {names.map((name, i) => (
            <li key={i} className="min-w-0 break-words">
              {visible(name)}
            </li>
          ))}
          {more > 0 && <li>… and {more} more</li>}
        </ul>
      </Collapsible>
    </div>
  );
}

function outcome({ state, closed_by, kind }: OrbitQuestionDetail): string {
  if (state === "withdrawn") return "No longer asked";
  const by = closed_by ? ` by ${closed_by.name}` : "";
  if (kind === "in") return `Answered${by}: ${state === "allowed" ? "it is in" : "it is not in"}`;
  return `${state === "allowed" ? "Allowed" : "Refused"}${by}`;
}

interface AnswerProps {
  question: OrbitQuestion;
  labelId: string;
  gone: boolean;
  now?: OrbitQuestionDetail;
  /** What it is about is on screen: nothing is allowed unseen. */
  ready: boolean;
}

/** The two answers, and in their place what became of it. */
function Answer({ question, labelId, gone, now, ready }: AnswerProps) {
  const send = useAnswerOrbit();
  const ended = send.data ?? (now && now.state !== "open" ? now : undefined);
  const { yes, no, then } = KINDS[question.kind] ?? (now?.undone === false ? { ...FILE, then: LASTING } : FILE);
  const button = (text: string, allow: boolean, look: string) => (
    <button
      type="button"
      className={`btn ${look}`}
      aria-describedby={labelId}
      disabled={gone || send.isPending || (allow && !ready)}
      onClick={() => send.mutate({ id: question.id, allow })}
    >
      {text}
    </button>
  );
  return (
    <div className="mt-3 grid gap-2">
      <div role="status" className="empty:hidden">
        {ended && (
          <p
            ref={send.data && focusIfLost}
            tabIndex={-1}
            className="text-right text-[13px] font-medium text-fg-2 outline-none"
          >
            {outcome(ended)}
          </p>
        )}
      </div>
      {send.error && !ended && <p className="text-[13px] text-danger">Could not answer. {describeError(send.error)}</p>}
      {!ended && (
        <div className="flex flex-wrap items-center justify-end gap-2">
          <p className="min-w-0 flex-1 basis-60 text-xs text-muted">{then}</p>
          <div className="ml-auto flex gap-2">
            {button(no, false, question.kind === "in" ? "" : "text-danger")}
            {button(yes, true, "btn-primary")}
          </div>
        </div>
      )}
    </div>
  );
}
