import { useState } from "react";

/**
 * The saved value an editor of a list started from (`base`), for a value the page may load again while it is edited:
 * a refetch, or the latest after a conflict of another section. A new value is taken at once while nothing is edited
 * (`onTake` puts the editor's rows back to it). While something is, it only makes `stale` true: the edit was based on
 * a value saved over since, so the next save must not replace it but `take` the latest and say so.
 */
export function useEditBase<T>({
  latest,
  equal,
  edited,
  onTake,
}: {
  latest: T;
  equal: (a: T, b: T) => boolean;
  /** Whether the editor's rows differ from `base`. */
  edited: (base: T) => boolean;
  onTake: (value: T) => void;
}) {
  const [base, setBase] = useState(latest);
  // The last value received, so that each new one is looked at once.
  const [seen, setSeen] = useState(latest);
  const [stale, setStale] = useState(false);
  const take = (value: T) => {
    setBase(value);
    setStale(false);
    onTake(value);
  };
  // State adjusted while rendering, as React advises for a prop that changed, rather than in an effect.
  if (!equal(latest, seen)) {
    setSeen(latest);
    if (!equal(latest, base)) {
      if (edited(base)) setStale(true);
      else take(latest);
    }
  }
  return { base, stale, take };
}
