import { type ReactNode, useCallback } from "react";
import type { ShownFiles } from "../../shared/lib/fileLinks";
import { useActors, useNamedTasks } from "../tasks";
import { describe } from "./describe";
import type { TaskEvent } from "./types";

/** How a mention `#12` is shown: as its task, once loaded. */
export type MentionOf = (id: number) => ReactNode;

/** The name of agent `id`, shown for a mention `@7`; none for an id that is not an agent's. */
export type AgentOf = (id: number) => string | undefined;

/** How the files of a task are shown. */
export type FilesOf = (taskId: number) => ShownFiles;

/** The text written in an event: a comment, a question or an answer; none for the other events. */
function textOf(event: TaskEvent): string | null {
  if (event.type === "commented") return event.changes.body;
  if (event.type === "asked") return event.changes.question;
  if (event.type === "answered") return event.changes.answer;
  return null;
}

/**
 * How the timeline describes these events, each `#12` of their texts shown as its task:
 * the tasks of all of them are read at once. Each `@7` is shown as the agent's name, and each
 * file by `filesOf` its task.
 */
export function useDescribeWithTasks(events: TaskEvent[], filesOf?: FilesOf) {
  const mention = useNamedTasks(events.map(textOf).filter((text) => text !== null));
  const { data: actors } = useActors();
  const agent = useCallback<AgentOf>((id) => actors?.find((a) => a.id === id && a.kind === "agent")?.name, [actors]);
  return useCallback(
    (event: TaskEvent) => describe(event, mention, agent, filesOf?.(event.task_id)),
    [mention, agent, filesOf],
  );
}
