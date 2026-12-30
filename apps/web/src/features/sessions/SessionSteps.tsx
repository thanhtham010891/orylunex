import { useState } from "react";
import { formatTime } from "../../shared/lib/format";
import { Section } from "../../shared/ui/Feedback";
import { type SessionStep, useAgentSessions, useSessionSteps } from "./api";
import { whyStuck } from "./SessionLine";

const SHOWN_FIRST = 8;

/** What the session of a task did last, step by step, the newest first; nothing without a session. One that is stuck, or
 * not heard of, is not said to be at work, nor is its last step. Why it is stuck is said by its line, and is no step. */
export function SessionSteps({ task, assignee }: { task: number; assignee: number }) {
  const [session] = useAgentSessions((s) => s.task_id === task && s.actor_id === assignee);
  return session && !whyStuck(session) ? (
    <Steps key={session.id} id={session.id} atWork={session.heard && session.state === "running"} />
  ) : null;
}

function Steps({ id, atWork }: { id: string; atWork: boolean }) {
  const steps = [...useSessionSteps(id)].reverse();
  const [all, setAll] = useState(false);
  if (!steps.length) return null;
  return (
    <Section
      id="session-steps-heading"
      icon="play"
      title={atWork ? "Agent at work" : "Last steps of the agent"}
      bodyClassName="px-4 py-3"
    >
      <ol className="grid gap-1.5 text-xs">
        {(all ? steps : steps.slice(0, SHOWN_FIRST)).map((step, i) => (
          // Steps have no id; counted from the oldest, one keeps its place as others come above it.
          <Step key={steps.length - i} step={step} atWork={atWork} />
        ))}
      </ol>
      {steps.length > SHOWN_FIRST && (
        <button type="button" className="btn btn-ghost mt-2 h-7 px-2 text-xs" onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${steps.length}`}
        </button>
      )}
    </Section>
  );
}

function Step({ step, atWork }: { step: SessionStep; atWork: boolean }) {
  const running = step.state === "running" && atWork;
  return (
    <li className="flex gap-3">
      <time dateTime={step.at} className="shrink-0 text-muted tabular-nums">
        {formatTime(step.at)}
      </time>
      <span className={`min-w-0 flex-1 font-mono break-words ${running ? "text-fg" : "text-fg-2"}`}>{step.text}</span>
      {step.state !== "done" && (
        <span className={`shrink-0 ${running ? "text-success" : "text-warning"}`}>
          {running ? "Running" : step.state === "failed" ? "Failed" : "Not finished"}
        </span>
      )}
    </li>
  );
}
