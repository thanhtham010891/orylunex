/** What a failed read means for the screen: an error in its place, or only that what it shows may be old. */
import type { Query, QueryClient } from "@tanstack/react-query";
import { ApiError } from "./http";

/** The answers that asking again does not change: not allowed, gone, not valid. */
const FINAL = new Set([403, 404, 422]);
const isFinal = (error: unknown) => error instanceof ApiError && FINAL.has(error.status);

/**
 * The error to show in place of what was asked for, or null. A query that loaded once keeps its data when a later
 * refresh fails: the page stays, with what is being typed on it, and `RefreshNotice` says it. Not when the server
 * answered that the thing is gone. Every page and panel tests this, never a query's `error` alone.
 */
export const blockingError = (error: Error | null, data: unknown): Error | null =>
  data === undefined || isFinal(error) ? error : null;

/** Whether a query shows data that its last refresh could not renew. A session that ended has its own screen. */
export function isOutdated({ state, meta }: Query): boolean {
  if (state.status !== "error" || state.data === undefined || meta?.ownNotice) return false;
  return !isFinal(state.error) && !(state.error instanceof ApiError && state.error.status === 401);
}

/** Loads the failed queries on screen again. */
export const retryFailed = (client: QueryClient) =>
  client.refetchQueries({ type: "active", predicate: (query) => query.state.status === "error" });
