import { type FormEvent, useState } from "react";
import { Link } from "react-router";
import { describeError } from "../../shared/api/errors";
import { LIMITS, tooLong } from "../../shared/api/limits";
import { formatDateTime, plural } from "../../shared/lib/format";
import { blockingError } from "../../shared/api/refresh";
import { EmptyState, QueryError, Section, SkeletonList } from "../../shared/ui/Feedback";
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

/** The questions agents asked the people (about one project, or Home), the oldest first, each with a box to answer
 * it. `others`: something else waits on the page, or may: then no question is nothing to say. */
export function WaitingQuestions({ project, others = false }: { project?: number | "none"; others?: boolean }) {
  const questions = useWaitingQuestions(project);
  const { shown, left, draft } = useKeptQuestions(questions.items);
  if (questions.isLoading) return <SkeletonList count={2} />;
  if (questions.error) return <QueryError error={questions.error} what="Questions" />;
  if (shown.length === 0)
    return others ? null : (
      <EmptyState
        icon="message"
        title="Nothing waits for you"
        message="When an agent needs a decision, its question or its proposal shows here. So does a task it is stuck on."
      />
    );
  return (
    <>
      <ol className="grid gap-3">
        {shown.map((q) => (
          <QuestionCard
            key={q.id}
            question={q}
            left={left(q)}
            onDraft={draft}
            project={project === "none" ? undefined : project}
          />
        ))}
      </ol>
      <ShowMore list={questions} shown={questions.items.length} className="mt-4" />
    </>
  );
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
          <QuestionCard key={q.id} question={q} left={left(q)} onDraft={draft} project={project} onTask />
        ))}
      </ol>
    </Section>
  );
}

/** `left`: it no longer waits here. `onTask`: shown on the task's own page, which names the task already. */
function QuestionCard({
  question,
  left,
  onDraft,
  project,
  onTask = false,
}: {
  question: Question;
  left: boolean;
  onDraft: (question: Question, has: boolean) => void;
  project?: number;
  onTask?: boolean;
}) {
  const [answer, setAnswer] = useState("");
  const send = useAnswer();
  const over = tooLong(answer, LIMITS.answer);
  // Sending one's own answer takes the question off the list too.
  const { data: now } = useQuestion(question.id, left && !send.isPending && !send.isSuccess);
  const answered = left && now?.answer != null ? now : null;
  const disabled = !answer.trim() || !!over || send.isPending;
  const labelId = `question-${question.id}`;
  const own = question.task.id;
  const named = useNamedTasks(question.question.includes("#") ? [`#${own}`, question.question] : []);
  // Once answered, the card only waits to go.
  const guard = useUnsavedGuard(!!answer.trim() && !send.isSuccess && !answered);

  function write(text: string) {
    setAnswer(text);
    onDraft(question, !!text.trim());
  }

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if (disabled || answered) return;
    send.mutate({ id: question.id, answer }, { onSuccess: () => onDraft(question, false) });
  }

  return (
    <li className={onTask ? "" : "card min-w-0 px-4 py-3.5"} aria-labelledby={labelId}>
      <p id={labelId} className="break-words text-xs text-muted">
        {!onTask && (
          <>
            <Link to={`/tasks/${question.task.id}#comments`} className="font-medium text-fg-2 hover:text-primary">
              #{question.task.id} {question.task.title}
            </Link>
            {" · "}
            {question.task.attachments > 0 && (
              <>
                <Link
                  to={`/tasks/${question.task.id}#attachments`}
                  className="font-medium text-primary hover:underline"
                >
                  {plural(question.task.attachments, "file")}
                </Link>
                {" · "}
              </>
            )}
          </>
        )}
        {question.asked_by ? question.asked_by.name : "an assistant"} asked
        {question.asked_first && ` ${question.asked_first.name} first`}, {formatDateTime(question.asked_at)}
      </p>
      <div className="my-2 text-[13px]">
        <Markdown text={question.question} mention={(id) => named(id, own)} byAgent />
      </div>
      {project !== undefined && <TaskCode project={project} task={own} />}
      <form onSubmit={submit} className="grid gap-2">
        <textarea
          aria-label={`Answer to question ${question.id}`}
          placeholder="Your answer (markdown)…"
          className="input min-h-16 resize-y py-2 text-[13px]"
          rows={2}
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
              <p className="font-medium">Answered by {answered.answered_by?.name ?? "someone else"}</p>
              <Markdown text={answered.answer ?? ""} />
            </>
          )}
        </div>
        {send.error && !answered && (
          <p className="text-[13px] text-danger">Could not answer. {describeError(send.error)}</p>
        )}
        <div className="flex justify-end">
          {answered ? (
            <button type="button" className="btn btn-sm" onClick={() => write("")}>
              Dismiss
            </button>
          ) : (
            <button type="submit" className="btn btn-primary btn-sm" disabled={disabled}>
              {send.isPending ? "Answering…" : "Answer"}
            </button>
          )}
        </div>
      </form>
      {guard}
    </li>
  );
}
