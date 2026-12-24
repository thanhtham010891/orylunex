import { describe, expect, it } from "vitest";
import { ROW } from "./chartParts";
import { rowsNear } from "./useVisibleRows";

describe("rowsNear", () => {
  const near = (firstVisible: number, count = 5000) => rowsNear(-firstVisible * ROW, 20 * ROW, count);

  it("covers the window with rows to spare on both sides, whatever the scroll", () => {
    for (const first of [0, 7, 300, 301, 4980]) {
      const { from, to } = near(first);
      expect(from).toBeLessThanOrEqual(Math.max(0, first - 10));
      expect(to).toBeGreaterThanOrEqual(Math.min(5000, first + 30));
      expect(to - from).toBeLessThanOrEqual(60);
    }
  });

  it("stays the same for a small scroll, so nothing is rendered again", () => {
    expect(near(301)).toEqual(near(305));
  });

  it("draws no row while the chart is far above or below the window", () => {
    const below = rowsNear(100 * ROW, 20 * ROW, 50);
    const above = rowsNear(-100 * ROW, 20 * ROW, 50);
    expect([below.to - below.from, above.to - above.from]).toEqual([0, 0]);
  });

  it("draws a short chart whole", () => {
    expect(near(0, 12)).toEqual({ from: 0, to: 12 });
  });
});
