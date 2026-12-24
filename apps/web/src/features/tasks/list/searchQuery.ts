import { LIMITS } from "../../../shared/api/limits";
import { INVALID_TAG } from "../../../shared/lib/format";
import type { Priority, TaskType } from "../types";

/*
 * The search box of a task list holds its filters as words: "#bug !high is:milestone @dev-bot login" is the tasks
 * tagged bug, of high priority, that are milestones, assigned to dev-bot, with "login" in the title or the description.
 */

/** What a search asks for. `types` and `tags`: any of the types, every one of the tags. */
export interface SearchFilters {
  text: string;
  tags: string[];
  priority?: Priority;
  types: string[];
  overdue: boolean;
  /** An actor's name, "me" (whoever is signed in), or "none": the tasks assigned to nobody. */
  assignee?: string;
}

/** The word after `is:` of each task type. */
export const TYPE_WORD: Record<TaskType, string> = { normal: "task", schedule: "run", milestone: "milestone" };
/** The task types, in the order they are written. */
export const TYPES = Object.keys(TYPE_WORD) as TaskType[];
export const PRIORITIES: Priority[] = ["high", "medium", "low"];
export const OVERDUE = "is:overdue";
/** An actor's name (actors/models.py), or "none". */
export const ASSIGNEE_NAME = /^[A-Za-z][\w.-]{0,39}$/;

/** `text` as a tag (lower case, one form of each accent), or undefined when it cannot be one. */
export function asTag(text: string | null | undefined): string | undefined {
  const tag = text?.trim().toLowerCase().normalize("NFC");
  return tag && !INVALID_TAG.test(tag) && !tag.includes(",") && tag.length <= LIMITS.tagLength ? tag : undefined;
}

function typeOf(word: string): TaskType | undefined {
  return TYPES.find((t) => `is:${TYPE_WORD[t]}` === word);
}

/**
 * The filters of a search. A word that looks like a filter but is not one (`!urgent`, `is:closed`, an 11th tag) stays
 * text and is listed in `unknown`; a "#" alone, or before what cannot be a tag, is only text.
 */
export function parseSearch(search: string): SearchFilters & { unknown: string[] } {
  const found: SearchFilters & { unknown: string[] } = { text: "", tags: [], types: [], overdue: false, unknown: [] };
  const text: string[] = [];
  for (const word of search.trim().split(/\s+/).filter(Boolean)) {
    const lower = word.toLowerCase();
    const tag = word.startsWith("#") ? asTag(word.slice(1)) : undefined;
    const priority = PRIORITIES.find((p) => `!${p}` === lower);
    const type = typeOf(lower);
    const name = word.startsWith("@") && ASSIGNEE_NAME.test(word.slice(1)) ? word.slice(1) : undefined;
    const assignee = name?.toLowerCase() === "none" ? "none" : name;
    if (assignee && !found.assignee) {
      found.assignee = assignee;
    } else if (tag && (found.tags.includes(tag) || found.tags.length < LIMITS.tags)) {
      if (!found.tags.includes(tag)) found.tags.push(tag);
    } else if (priority && !found.priority) {
      found.priority = priority;
    } else if (type) {
      if (!found.types.includes(type)) found.types.push(type);
    } else if (lower === OVERDUE) {
      found.overdue = true;
    } else {
      text.push(word);
      if (tag || priority || assignee || /^(!|is:)./.test(lower)) found.unknown.push(word);
    }
  }
  found.text = text.join(" ");
  return found;
}

/** The filters as the user would type them, the text last. */
export function writeSearch({ text, tags, priority, types, overdue, assignee }: SearchFilters): string {
  return [
    ...tags.map((t) => `#${t}`),
    ...(priority ? [`!${priority}`] : []),
    ...(assignee ? [`@${assignee}`] : []),
    ...TYPES.filter((t) => types.includes(t)).map((t) => `is:${TYPE_WORD[t]}`),
    ...(overdue ? [OVERDUE] : []),
    ...(text ? [text] : []),
  ].join(" ");
}

/** The word that ends at `caret`, and where it starts: the word being typed. */
export function tokenAt(search: string, caret: number): { token: string; start: number } {
  const before = search.slice(0, caret);
  const start = before.search(/\S*$/);
  return { token: before.slice(start), start };
}
