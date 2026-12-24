import { useIsFetching } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import { keys } from "../../../shared/api/keys";
import { useLoadedTask } from "../api";

const NONE: ReadonlySet<number> = new Set();

/**
 * The tasks picked in the list to change at once. `scope` names what the list shows (its filters): when it changes,
 * the selection empties, so nothing hidden stays selected. For the same reason, a task that is no longer listed after
 * a refresh is unselected, and counted in `left` until the selection is changed by hand.
 */
export function useSelection(scope: string) {
  const [state, setState] = useState<{ scope: string; ids: ReadonlySet<number>; left: number } | null>(null);
  const loaded = useLoadedTask();
  // On the board a task can be between two columns until all of them are back.
  const settled = useIsFetching({ queryKey: keys.allTaskPages }) === 0;
  if (state && state.scope !== scope) setState({ scope, ids: NONE, left: 0 });
  else if (state && settled) {
    const listed = [...state.ids].filter((id) => loaded(id));
    const left = state.ids.size - listed.length;
    if (left) setState({ scope, ids: new Set(listed), left: state.left + left });
  }
  // The same function on every render: the rows are memoized.
  const toggle = useCallback(
    (id: number) =>
      setState((s) => {
        if (!s) return s;
        const ids = new Set(s.ids);
        if (!ids.delete(id)) ids.add(id);
        return { ...s, ids, left: 0 };
      }),
    [],
  );
  return {
    /** Whether the rows show their selection boxes. */
    selecting: state !== null,
    ids: state?.ids ?? NONE,
    /** How many selected tasks left the list since. */
    left: state?.left ?? 0,
    start: () => setState({ scope, ids: NONE, left: 0 }),
    stop: () => setState(null),
    toggle,
    set: (ids: number[]) => setState((s) => s && { ...s, ids: new Set(ids), left: 0 }),
  };
}
