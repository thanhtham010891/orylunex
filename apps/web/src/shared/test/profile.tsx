/** Measuring render cost with React's Profiler: `pnpm run profile`, not part of `pnpm test`. */
import { act } from "@testing-library/react";
import { Profiler, type ProfilerOnRenderCallback, type ReactNode } from "react";

/** The commits of one profiled tree: how long React spent rendering each (ms). */
export function profiler(id: string) {
  const commits: { phase: string; ms: number }[] = [];
  const onRender: ProfilerOnRenderCallback = (_id, phase, actualDuration) => {
    commits.push({ phase, ms: actualDuration });
  };
  return {
    wrap: (ui: ReactNode) => (
      <Profiler id={id} onRender={onRender}>
        {ui}
      </Profiler>
    ),
    /** Total render time of the commits since the last call, and how many there were. */
    take() {
      const taken = commits.splice(0);
      return { commits: taken.length, ms: Math.round(taken.reduce((sum, c) => sum + c.ms, 0) * 10) / 10 };
    },
    /** Runs `step` and returns the render time it caused. */
    async measure(step: () => unknown) {
      commits.splice(0);
      await act(async () => {
        await step();
      });
      return this.take();
    },
  };
}

/** Prints one line of results, so a run can be copied into the profile notes. */
export function report(screen: string, step: string, result: { commits: number; ms: number }) {
  console.log(`PROFILE | ${screen} | ${step} | ${result.commits} commits | ${result.ms} ms`);
}
