import { type ReactNode, useCallback } from "react";
import type { ShownFiles } from "../../shared/lib/fileLinks";
import { useActors, useNamedTasks } from "../tasks";
import { describe } from "./describe";
import type { TaskEvent } from "./types";

/** How a mention `#12` is shown: as its task, once loaded. `from`: the task an agent wrote it on. */
export type MentionOf = (id: number, from?: number) => ReactNode;

/** The name of agent `id`, shown for a mention `@7`; none for an id that is not an agent's. */
export type AgentOf = (id: number) => string | undefined;

/** How the files of a task are shown. */
export type FilesOf = (taskId: number) => ShownFiles;

/** The texts written in an event: a comment, a question or an answer with its question; none for the other events. With
 * one that an agent wrote comes the task it is on, when it names others: its project says which of them are meant. */
function textsOf(event: TaskEvent): string[] {
  const own = event.type === "commented" ? event.changes.body : event.type === "asked" ? event.changes.question : null;
  const texts = event.type === "answered" ? [event.changes.answer, event.changes.question] : own === null ? [] : [own];
  const byAgent = event.type !== "commented" || event.actor?.kind === "agent";
  return byAgent && texts.some((text) => text.includes("#")) ? [`#${event.task_id}`, ...texts] : texts;
}

/**
 * How the timeline describes these events, each `#12` of their texts shown as its task:
 * the tasks of all of them are read at once. Each `@7` is shown as the agent's name, and each
 * file by `filesOf` its task.
 */
export function useDescribeWithTasks(events: TaskEvent[], filesOf?: FilesOf) {
  const mention = useNamedTasks(events.flatMap(textsOf));
  const { data: actors } = useActors();
  const agent = useCallback<AgentOf>((id) => actors?.find((a) => a.id === id && a.kind === "agent")?.name, [actors]);
  return useCallback(
    (event: TaskEvent) => describe(event, mention, agent, filesOf?.(event.task_id)),
    [mention, agent, filesOf],
  );
}
