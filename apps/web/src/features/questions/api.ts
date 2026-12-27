import { queryOptions, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef } from "react";
import { json, page, qs, send } from "../../shared/api/http";
import { keys } from "../../shared/api/keys";
import { usePages } from "../../shared/api/usePages";
import type { Question, WaitingCount } from "./types";

const QUESTIONS_PAGE = 20;

export const questionsApi = {
  /** The questions waiting for an answer, the oldest first, with how many wait in all. */
  waiting: (project: number | "none" | undefined, offset = 0, signal?: AbortSignal) =>
    page<Question>(`/api/questions${qs({ project, limit: QUESTIONS_PAGE, offset: offset || undefined })}`, { signal }),
  counts: (signal?: AbortSignal) => json<WaitingCount[]>("/api/questions/counts", { signal }),
  /** Every question of a task still waiting, whoever it waits for: the people, or the PM of its project's agents. */
  ofTask: (task: number, signal?: AbortSignal) => page<Question>(`/api/questions${qs({ task })}`, { signal }),
  one: (id: number, signal?: AbortSignal) => json<Question>(`/api/questions/${id}`, { signal }),
  answer: (id: number, answer: string) => json<Question>(`/api/questions/${id}/answer`, send("POST", { answer })),
};

/** The questions waiting for the people (about one project, or Home), loaded page by page. */
export const useWaitingQuestions = (project?: number | "none") =>
  usePages(keys.waitingQuestions(project), (offset, signal) => questionsApi.waiting(project, offset, signal));

const countsQuery = queryOptions({
  queryKey: keys.questionCounts,
  queryFn: ({ signal }) => questionsApi.counts(signal),
});

/** Where questions and proposals wait for the people: in each project (its id) and in Home ("none"), and how many in all. */
export function useWaitingCounts() {
  const { data } = useQuery(countsQuery);
  return useMemo(() => {
    const by = new Map((data ?? []).map((c) => [c.project ?? "none", c.waiting] as const));
    return { in: (scope: number | "none") => by.get(scope) ?? 0, total: [...by.values()].reduce((a, b) => a + b, 0) };
  }, [data]);
}

/**
 * Asks every 30 seconds, while the tab is visible, how much waits, and loads the questions and proposals on screen again
 * when that changed: one passed on by the PM, or left by it for 4 hours, comes to the people with no event in the history.
 * Used once, by what is always there.
 */
export function useFollowWaiting() {
  const client = useQueryClient();
  const { data: counts } = useQuery({ ...countsQuery, refetchInterval: 30_000 });
  const seen = useRef(counts);
  useEffect(() => {
    if (seen.current && counts !== seen.current) {
      void client.invalidateQueries({
        queryKey: keys.questions,
        predicate: ({ queryKey }) => queryKey[1] !== keys.questionCounts[1],
      });
      void client.invalidateQueries({ queryKey: keys.proposals });
    }
    seen.current = counts;
  }, [counts, client]);
}

/** The questions of one task that wait, for the task's page. */
export const taskQuestionsQuery = (task: number) =>
  queryOptions({ queryKey: keys.taskQuestions(task), queryFn: ({ signal }) => questionsApi.ofTask(task, signal) });
export const useTaskQuestions = (task: number) =>
  useQuery({ ...taskQuestionsQuery(task), select: (found) => found.items });

/** Who answered a question that is no longer listed; asked only then. */
export const useQuestion = (id: number, enabled: boolean) =>
  useQuery({ queryKey: keys.question(id), queryFn: ({ signal }) => questionsApi.one(id, signal), enabled });

/** Answers a question; done once the list no longer shows it. The task's activity shows the answer. */
export function useAnswer() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, answer }: { id: number; answer: string }) => questionsApi.answer(id, answer),
    onSettled: (answered) =>
      Promise.all([
        client.invalidateQueries({ queryKey: keys.questions }),
        answered && client.invalidateQueries({ queryKey: keys.history(answered.task.id) }),
      ]),
  });
}
