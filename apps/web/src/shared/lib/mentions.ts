/**
 * `#12` as a word of its own names task 12: not `page#12`, `/#12`, `&#12;` nor
 * `##12`, and at most 15 digits, which a number holds exactly. The same rule as the server's (core/text.py), which
 * records the mentions.
 */
export const MENTION = /(?<![\p{L}\p{N}_#/&@])#([1-9][0-9]{0,14})(?![\p{L}\p{N}_])/gu;

/**
 * `@7` as a word of its own names agent 7: not `me@7`, `v1.@7` nor `@7-b`, and at
 * most 9 digits. The same rule as the server's (comments/service.py), which tells the agents they were named.
 */
export const AGENT_MENTION = /(?<![\p{L}\p{N}_.@/-])@([1-9][0-9]{0,8})(?![\p{L}\p{N}_-])/gu;

/** What texts can name at once, as the server reads them (MAX_MENTIONS of core/text.py). */
export const MAX_NAMED = 100;

/** The different tasks these texts name as `#12`: the first MAX_NAMED named, in the texts' order (a list shows its
 * newest first), then by number. A `#12` in code is counted too, though it is shown as written: asking for one more
 * task costs nothing. */
export function mentionedIds(texts: string[]): number[] {
  const ids = new Set<number>();
  for (const text of texts) for (const match of text.matchAll(MENTION)) ids.add(Number(match[1]));
  return [...ids].slice(0, MAX_NAMED).sort((a, b) => a - b);
}

/** The number of a search that is only `#12`: it opens that task. */
export function taskNumber(search: string): number | null {
  const match = /^#([1-9][0-9]{0,14})$/.exec(search.trim());
  return match ? Number(match[1]) : null;
}

/**
 * The mention being typed before the caret: `#` (a task) or `@` (an agent) at the start of a word, then what follows it
 * up to the caret (letters, digits, `-` or `_`; in the name of an agent `.` too), so `#chec` while writing `#checkout`.
 * Null when the caret is not in one.
 */
export function mentionAt(text: string, caret: number): { mark: "#" | "@"; query: string; start: number } | null {
  const typed = text.slice(0, caret);
  const task = /(?<![\p{L}\p{N}_#/&@])#([\p{L}\p{N}_-]{0,30})$/u.exec(typed);
  if (task) return { mark: "#", query: task[1] ?? "", start: task.index };
  const agent = /(?<![\p{L}\p{N}_.@/-])@([\p{L}\p{N}_.-]{0,30})$/u.exec(typed);
  return agent ? { mark: "@", query: agent[1] ?? "", start: agent.index } : null;
}
