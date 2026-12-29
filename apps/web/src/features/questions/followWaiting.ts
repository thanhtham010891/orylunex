import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { keys } from "../../shared/api/keys";
import { useCounts } from "./api";

/**
 * Asks every 30 seconds how much waits, in a hidden tab too, whose title shows it. When that changed, the questions and
 * proposals on screen are loaded again, those of a hidden tab once it is shown: one passed on by the PM, or left by it for
 * 4 hours, comes to the people with no event in the history. Used once, by what is always there.
 */
export function useFollowWaiting() {
  const client = useQueryClient();
  const { data: counts } = useCounts(30_000);
  const seen = useRef(counts);
  useEffect(() => {
    if (seen.current && counts !== seen.current) {
      const refetchType = document.hidden ? "none" : "active";
      void client.invalidateQueries({
        refetchType,
        queryKey: keys.questions,
        predicate: ({ queryKey }) => queryKey[1] !== keys.questionCounts[1],
      });
      void client.invalidateQueries({ refetchType, queryKey: keys.proposals });
    }
    seen.current = counts;
  }, [counts, client]);
}
