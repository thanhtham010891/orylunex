import { LIMITS } from "../../shared/api/limits";
import { INVALID_TAG } from "../../shared/lib/format";

/** What is wrong with these tags, or "". */
export function tagsError(tags: string[]): string {
  if (tags.length > LIMITS.tags) return `At most ${LIMITS.tags} tags.`;
  const wrong = tags.find((t) => INVALID_TAG.test(t) || t.length > LIMITS.tagLength);
  return wrong ? `“${wrong}”: a tag has no spaces, no #, a letter, and at most ${LIMITS.tagLength} characters.` : "";
}
