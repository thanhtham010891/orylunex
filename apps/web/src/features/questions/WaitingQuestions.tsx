import { type FormEvent, useState } from "react";
import { Link } from "react-router";
import { describeError } from "../../shared/api/errors";
import { ApiError } from "../../shared/api/http";
import { LIMITS, tooLong } from "../../shared/api/limits";
import { formatDateTime, plural } from "../../shared/lib/format";
import { blockingError } from "../../shared/api/refresh";
import { focusIfLost } from "../../shared/lib/focus";
import { headline } from "../../shared/lib/headline";
import { useKept } from "../../shared/lib/useKept";
import { QueryError } from "../../shared/ui/Feedback";
import { Section } from "../../shared/ui/Section";
import type { InboxSource } from "../../shared/ui/Inbox";
import { AskPane } from "../../shared/ui/AskPane";
import { Markdown } from "../../shared/ui/Markdown";
import { ShowMore } from "../../shared/ui/ShowMore";
import { useUnsavedGuard } from "../../shared/ui/useUnsavedGuard";
import { TaskCode } from "../orbit";
import { useNamedTasks } from "../tasks";
import { useAnswer, useQuestion, useTaskQuestions, useWaitingQuestions } from "./api";
import type { Question } from "./types";

const NONE: Question[] = [];

/**
 * The questions to show: those that wait, and those with an answer being written that no longer do, so that nothing typed
 * goes when someone else answers first. `draft` says whether one has such an answer.
 */
function useKeptQuestions(waiting: Question[]) {
  const [drafted, setDrafted] = useState<Question[]>([]);
  const left = drafted.filter((d) => !waiting.some((q) => q.id === d.id));
  return {
    shown: left.length ? [...waiting, ...left].sort((a, b) => a.id - b.id) : waiting,
    left: (question: Question) => left.includes(question),
    draft: (question: Question, has: boolean) =>
      setDrafted((all) => {
        const others = all.filter((d) => d.id !== question.id);
        return has ? [...others, question] : others;
      }),
  };
}

/** On Waiting for you: the questions agents asked the people (about one project, or Home), and those that waited since
 * the page was opened. */
export function useQuestionItems(project: number | "none"): InboxSource {
  const questions = useWaitingQuestions(project);
  return {
    what: "Questions",
    isLoading: questions.isLoading,
    error: questions.error,
    items: useKept(questions.items).map(({ item, gone }) => ({
      key: `question-${item.id}`,
      kind: "Question",
      icon: "message",
      at: item.asked_at,
      title: headline(item.question)?.title ?? item.task.title,
      gone,
      pane: <QuestionCard question={item} left={gone} project={project === "none" ? undefined : project} />,
    })),
    more: questions.total - questions.items.length,
    below: <ShowMore list={questions} shown={questions.items.length} what="questions" className="p-4" />,
  };
}

/** On a task's page, the questions of the task that still wait, whoever they wait for: a person may answer one
 * that waits for the PM of the project's agents too. Nothing while none waits. */
export function TaskQuestions({ task, project }: { task: number; project?: number }) {
  const { data: questions, error } = useTaskQuestions(task);
  const { shown, left, draft } = useKeptQuestions(questions ?? NONE);
  if (blockingError(error, questions)) return <QueryError error={error} what="Questions" />;
  if (!shown.length) return null;
  return (
    <Section id="task-questions" icon="message" title="Questions" count={shown.length}>
      <ol className="grid gap-3">
        {shown.map((q) => (
          <QuestionCard key={q.id} question={q} left={left(q)} onDraft={draft} project={project} />
        ))}
      </ol>
    </Section>
  );
}

/** `left`: it no longer waits here. `onDraft`: among others on the task's own page, which names the task already, and
 * which keeps one that left only while an answer is written in it. */
function QuestionCard({
  question,
  left,
  onDraft,
  project,
}: {
  question: Question;
  left: boolean;
  onDraft?: (question: Question, has: boolean) => void;
  project?: number;
}) {
  const onTask = !!onDraft;
  const [answer, setAnswer] = useState("");
  const send = useAnswer();
  const over = tooLong(answer, LIMITS.answer);
  // On the task, sending one's own answer takes the question away.
  const { data: now, error: lost } = useQuestion(question.id, left && !(onTask && (send.isPending || send.isSuccess)));
  const answered = left && now?.answer != null ? now : null;
  const inTrash = left && lost instanceof ApiError && lost.status === 404;
  const disabled = inTrash || !answer.trim() || !!over || send.isPending || send.isSuccess;
  const labelId = `question-${question.id}`;
  const own = question.task.id;
  const { title, rest } = (!onTask && headline(question.question)) || { title: "", rest: question.question };
  const asker = question.asked_by?.name ?? "an assistant";
  const named = useNamedTasks(question.question.includes("#") ? [`#${own}`, question.question] : []);
  // Once answered, the card only waits to go.
  const guard = useUnsavedGuard(
    !!answer.trim() && !send.isSuccess && !answered,
    "Your answer to a question is not sent, and will be lost.",
  );

  function write(text: string) {
    setAnswer(text);
    onDraft?.(question, !!text.trim());
  }

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if (disabled || answered) return;
    send.mutate({ id: question.id, answer }, { onSuccess: () => onDraft?.(question, false) });
  }

  const line = (
    <p id={labelId}>
      {asker} asked
      {question.asked_first && ` ${question.asked_first.name} first`}
      {!onTask && (
        <>
          {" about "}
          <Link to={`/tasks/${own}#comments`} className="font-medium text-fg-2 hover:text-primary">
            #{own} {question.task.title}
          </Link>
          {question.task.attachments > 0 && (
            <>
              {" · "}
              <Link to={`/tasks/${own}#attachments`} className="font-medium text-primary hover:underline">
                {plural(question.task.attachments, "file")}
              </Link>
            </>
          )}
        </>
      )}
      , {formatDateTime(question.asked_at)}
    </p>
  );
  const matter = (
    <>
      {rest && (
        <div className={onTask ? "my-2 text-[13px]" : "mb-4 [&_.md]:text-[15px]"}>
          <Markdown text={rest} mention={(id) => named(id, own)} byAgent />
        </div>
      )}
      {project !== undefined && <TaskCode project={project} task={own} />}
    </>
  );
  const answers = (
    <>
      <form onSubmit={submit} className="grid gap-2">
        <textarea
          aria-label={`Answer to question ${question.id}`}
          placeholder="Your answer (markdown)…"
          className={`input resize-y py-2 ${onTask ? "min-h-16 text-[13px]" : "min-h-[88px] text-[15px]"}`}
          rows={onTask ? 2 : 3}
          value={answer}
          readOnly={!!answered}
          onChange={(e) => write(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submit();
          }}
        />
        {over && <p className="text-[13px] text-danger">{over}</p>}
        <div role="status" className="text-[13px] text-fg-2 empty:hidden">
          {answered && (
            <>
              <p ref={send.isSuccess ? focusIfLost : undefined} tabIndex={-1} className="font-medium outline-none">
                Answered by {answered.answered_by?.name ?? "someone else"}
              </p>
              <div className="max-h-[35vh] overflow-y-auto">
                <Markdown text={answered.answer ?? ""} />
              </div>
            </>
          )}
        </div>
        {send.error && !answered && (
          <p className="text-[13px] text-danger">Could not answer. {describeError(send.error)}</p>
        )}
        <div className="flex flex-wrap items-center justify-end gap-3">
          {!onTask && !answered && (
            <span className="mr-auto text-[13px] text-muted">
              {inTrash
                ? "It no longer waits: its task is in the trash."
                : left && now
                  ? "It no longer waits here."
                  : `${question.asked_by ? asker : "It"} goes on once you answer.`}
            </span>
          )}
          {answered ? (
            onTask && (
              <button type="button" className="btn btn-sm" onClick={() => write("")}>
                Dismiss
              </button>
            )
          ) : (
            <button type="submit" className={`btn btn-primary ${onTask ? "btn-sm" : ""}`} disabled={disabled}>
              {send.isPending ? "Answering…" : "Answer"}
            </button>
          )}
        </div>
      </form>
      {guard}
    </>
  );
  if (!onTask)
    return (
      <AskPane labelledBy={labelId} title={title} by={asker} line={line} answers={answers}>
        {matter}
      </AskPane>
    );
  return (
    <li className="min-w-0" aria-labelledby={labelId}>
      <div className="text-xs break-words text-muted">{line}</div>
      {matter}
      <div className="mt-3">{answers}</div>
    </li>
  );
}
