import { useEffect, useState } from "react";
import { mentionAt } from "../lib/mentions";
import type { MentionOption } from "./MentionList";

/** What a mention typed (`#chec`) offers: `onQuery` gets the text after `#` (null when none is typed), and `options`
 * are the tasks found for it. `agents`: those `@` offers, by name or number. */
export interface Mentions {
  options: MentionOption[];
  onQuery: (query: string | null) => void;
  agents?: MentionOption[];
}

/** The agent of that number first, then those whose number starts so, then those named so: Enter after `@2` calls 2. */
function agentsNamed(agents: MentionOption[], typed: string) {
  const rank = ({ id, title }: MentionOption) => {
    if (String(id) === typed) return 0;
    if (typed && String(id).startsWith(typed)) return 1;
    return title.toLowerCase().includes(typed.toLowerCase()) ? 2 : 3;
  };
  return agents.filter((a) => rank(a) < 3).sort((a, b) => rank(a) - rank(b));
}

/** The mention being typed in `value`, what it offers, and which row is chosen (`at`). */
export function useOffer(value: string, mentions?: Mentions) {
  const [caret, setCaret] = useState<number | null>(null);
  const [active, setActive] = useState(0);
  // The mention whose offer Escape closed: closed until another one is typed.
  const [closedAt, setClosedAt] = useState<number | null>(null);
  const typing = mentions && caret !== null ? mentionAt(value, caret) : null;
  const mark = typing?.mark ?? "#";
  const open = typing && typing.start !== closedAt ? typing.query : null;
  const query = (mark === "#" && open) || null;
  const tasks = query !== null ? (mentions?.options ?? []) : [];
  const offered = mark === "@" && open !== null ? agentsNamed(mentions?.agents ?? [], open) : tasks;
  // The options can change under the arrows: the row chosen stays in the list.
  const at = Math.min(active, Math.max(offered.length - 1, 0));
  const onQuery = mentions?.onQuery;
  useEffect(() => {
    onQuery?.(query);
  }, [onQuery, query]);

  return { typing, mark, offered, at, caret, setCaret, setActive, setClosedAt };
}
